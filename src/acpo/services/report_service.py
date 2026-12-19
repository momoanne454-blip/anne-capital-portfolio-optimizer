"""Assemblage du contenu d'un rapport d'analyse de portefeuille.

Le service exécute les moteurs existants (risque, frontière efficiente) sur une allocation
donnée et produit un :class:`ReportBundle` : données tabulaires, textes et indicateurs, sans
mise en forme. Les rendus PDF et Excel (``acpo.reporting``) ne font que présenter ce contenu ;
aucun chiffre n'est calculé ni inventé au moment du rendu.

Les « recommandations » sont des constats quantitatifs déduits de règles explicites et
affichées avec leur seuil : ce ne sont pas des conseils en investissement personnalisés.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from acpo import __version__
from acpo.core.config import Settings
from acpo.core.enums import DataMode, Frequency
from acpo.core.errors import ACPOError
from acpo.persistence.db import Database
from acpo.quant.covariance import CovarianceMethod
from acpo.services.frontier_service import FrontierOutcome, FrontierRequest, run_frontier
from acpo.services.optimization_service import OptimizationRequest
from acpo.services.portfolio_service import snapshot
from acpo.services.risk_service import RiskOutcome, RiskRequest, run_risk

# Seuils des constats quantitatifs (affichés dans le rapport avec chaque constat).
GAP_THRESHOLD = 0.005          # écart de volatilité à la frontière (0,5 point)
MIN_EFFECTIVE_N = 5.0          # nombre effectif de titres (1 / HHI)
MAX_LINE_WEIGHT = 0.25
MAX_SECTOR_WEIGHT = 0.40
RISK_OVERWEIGHT = 1.5          # part du risque / poids
FAT_TAIL_RATIO = 1.2           # CVaR historique / CVaR normale
MIN_OBS = {Frequency.DAILY: 250, Frequency.WEEKLY: 104, Frequency.MONTHLY: 36}

MODEL_LIMITS = [
    "Les rendements espérés sont des moyennes historiques : ils sont estimés avec une forte "
    "erreur et ne prédisent pas les rendements futurs.",
    "La volatilité et les corrélations sont mesurées sur le passé ; elles augmentent "
    "généralement en période de crise (voir la sensibilité aux corrélations).",
    "À la BRVM, les titres peu échangés ont des cours figés plusieurs séances : leur "
    "volatilité et leurs corrélations mesurées sont alors sous-estimées.",
    "La VaR et la CVaR normales supposent des rendements gaussiens ; les versions "
    "historiques dépendent de la seule période observée.",
    "La matrice de covariance est régularisée (shrinkage) : cela réduit l'erreur d'estimation "
    "mais introduit un biais vers une structure simplifiée.",
    "Les scénarios de stress sont des hypothèses choisies par l'utilisateur, pas des "
    "prévisions ; les pires périodes historiques ne bornent pas les pertes futures.",
    "Les dividendes ne sont pris en compte que si les cours importés sont ajustés.",
    "Les coûts d'impact (écart achat-vente, profondeur du carnet) ne sont pas modélisés.",
]

METHODOLOGY = [
    "Rendements simples calculés à partir des cours de clôture validés de la base, à la "
    "fréquence choisie ; les trous de cotation ne sont pas comblés artificiellement.",
    "Annualisation : moyenne × N et écart-type × √N, où N (périodes par an) est mesuré sur "
    "les données réellement disponibles.",
    "Matrice de variance-covariance estimée avec la méthode indiquée (échantillon ou "
    "shrinkage Ledoit-Wolf / OAS), avec contrôle du conditionnement.",
    "Frontière efficiente de Markowitz : minimisation de w'Σw sous contrainte de rendement "
    "cible, somme des poids = 1, sans vente à découvert ; seuls les points dont le solveur a "
    "convergé et dont toutes les contraintes sont vérifiées sont retenus.",
    "Ratio de Sharpe = (Rp − Rf) / σp, calculé uniquement si le taux sans risque est "
    "renseigné avec sa date et sa source.",
    "VaR et CVaR à 95 % et 99 % : historiques, paramétriques normales et Cornish-Fisher "
    "(VaR corrigée de l'asymétrie et de l'aplatissement), sur une période et sur l'horizon "
    "indiqué.",
    "Contribution au risque : CRᵢ = wᵢ (Σw)ᵢ / σp ; la somme des contributions égale σp.",
    "Stress tests : chocs uniformes et chocs de marché transmis par le bêta de chaque titre, "
    "plus les pires périodes observées.",
]


@dataclass(frozen=True)
class ReportRequest:
    weights: Mapping[str, float]
    label: str
    source: str                                    # provenance de l'allocation
    capital: float = 10_000_000.0
    frequency: Frequency = Frequency.WEEKLY
    cov_method: CovarianceMethod = CovarianceMethod.LEDOIT_WOLF
    benchmark: str | None = "BRVM-C"
    horizon: int = 4
    uniform_shocks: Sequence[float] = (-0.10, -0.20, -0.30)
    market_shock: float | None = -0.20
    with_frontier: bool = True
    title: str = "Rapport d'analyse de portefeuille"
    author: str = "ANNE CAPITAL ADVISORY"


@dataclass
class ReportBundle:
    request: ReportRequest
    created: datetime
    demo: bool
    presentation: list[tuple[str, str]]
    metrics: list[tuple[str, float | None, str]]   # libellé, valeur, format (pct|num|fcfa)
    allocation: pd.DataFrame
    risk_levels: pd.DataFrame
    sectors: pd.Series
    correlation: pd.DataFrame
    stresses: pd.DataFrame
    data_used: list[str]
    hypotheses: list[str]
    methodology: list[str]
    recommendations: list[str]
    limits: list[str]
    warnings: list[str]
    portfolio_returns: pd.Series
    frontier_table: pd.DataFrame | None = None
    frontier_points: pd.DataFrame | None = None    # repères : libellé, volatilité, rendement
    corr_sensitivity: pd.DataFrame | None = None
    extras: dict[str, object] = field(default_factory=dict)

    def metric(self, label: str) -> float | None:
        for lab, v, _f in self.metrics:
            if lab == label:
                return v
        return None


def portfolio_weights(db: Database, pid: int, as_of: date, *, target: bool = False
                      ) -> tuple[dict[str, float], str, float]:
    """Pondérations d'un portefeuille enregistré : positions valorisées (trésorerie exclue,
    poids renormalisés sur les titres) ou allocation cible. Renvoie (poids, provenance,
    valeur des titres ou 0)."""
    snap = snapshot(db, pid, as_of)
    name = snap.record.name
    if target:
        if not snap.record.target:
            raise ACPOError(f"Le portefeuille « {name} » n'a pas d'allocation cible.")
        return (dict(snap.record.target),
                f"Allocation cible du portefeuille « {name} » ({snap.record.target_label}).",
                snap.valuation.total)
    lines = snap.valuation.lines
    mv = float(lines["valeur"].sum()) if not lines.empty else 0.0
    if mv <= 0:
        raise ACPOError(f"Le portefeuille « {name} » ne détient aucun titre valorisé.")
    w = {str(s): float(v) / mv for s, v in lines["valeur"].items() if v > 0}
    cash_share = snap.state.cash / snap.valuation.total if snap.valuation.total else 0.0
    src = (f"Positions du portefeuille « {name} » au {as_of.strftime('%d/%m/%Y')} ; "
           f"trésorerie ({cash_share * 100:.1f} % de la valeur) exclue de l'analyse de risque "
           "et poids renormalisés sur les titres.".replace(".", ",", 1))
    return w, src, mv


def _pct(x: float) -> str:
    return f"{x * 100:.1f} %".replace(".", ",").replace("-", "\u2212")


def _fcfa(x: float) -> str:
    return f"{x:,.0f} FCFA".replace(",", "\u202f")


def _recommendations(risk: RiskOutcome, fr: FrontierOutcome | None, req: ReportRequest,
                     sharpe: float | None, rf_doc: bool) -> list[str]:
    rep = risk.report
    out: list[str] = []
    if fr is not None and fr.user is not None:
        v_eff = fr.frontier.volatility_at(fr.user.expected_return)
        if v_eff is not None and fr.user.volatility - v_eff > GAP_THRESHOLD:
            out.append(
                f"Efficience : à rendement espéré égal ({_pct(fr.user.expected_return)}), la "
                f"frontière atteint une volatilité de {_pct(v_eff)} contre "
                f"{_pct(fr.user.volatility)} pour ce portefeuille (écart > "
                f"{GAP_THRESHOLD * 100:.1f} point). Une réallocation vers la frontière "
                "réduirait le risque sans réduire le rendement espéré historique."
                .replace("0.5", "0,5"))
        elif v_eff is not None:
            out.append("Efficience : le portefeuille est situé sur la frontière efficiente "
                       f"(écart de volatilité ≤ {GAP_THRESHOLD * 100:.1f} point)."
                       .replace("0.5", "0,5"))
    if rep.effective_n < MIN_EFFECTIVE_N:
        out.append(f"Diversification : nombre effectif de titres de {rep.effective_n:.1f} "
                   f"(1/HHI), inférieur à {MIN_EFFECTIVE_N:.0f}. Le portefeuille dépend "
                   "fortement de quelques lignes.".replace(".", ",", 1))
    w = risk.weights
    big = w[w > MAX_LINE_WEIGHT]
    for s, x in big.items():
        out.append(f"Concentration : {s} pèse {_pct(float(x))} (seuil d'alerte "
                   f"{_pct(MAX_LINE_WEIGHT)}).")
    sec = rep.sector_weights
    for s, x in sec[sec > MAX_SECTOR_WEIGHT].items():
        out.append(f"Concentration sectorielle : {s} représente {_pct(float(x))} (seuil "
                   f"d'alerte {_pct(MAX_SECTOR_WEIGHT)}).")
    c = rep.contributions
    hot = c[(c["part_risque"] > RISK_OVERWEIGHT * c["poids"]) & (c["part_risque"] > 0.15)]
    for s, r in hot.iterrows():
        out.append(f"Risque : {s} apporte {_pct(float(r['part_risque']))} du risque total "
                   f"pour {_pct(float(r['poids']))} du capital (rapport > "
                   f"{RISK_OVERWEIGHT:.1f}).".replace("1.5", "1,5"))
    for lv in rep.levels:
        if lv.cvar_normal > 0 and lv.cvar_hist > FAT_TAIL_RATIO * lv.cvar_normal:
            out.append(f"Queues épaisses : à {lv.level * 100:.0f} %, la CVaR historique "
                       f"({_pct(lv.cvar_hist)}) dépasse de plus de "
                       f"{(FAT_TAIL_RATIO - 1) * 100:.0f} % la CVaR normale "
                       f"({_pct(lv.cvar_normal)}) : le modèle gaussien sous-estime les "
                       "pertes extrêmes.")
            break
    if risk.stresses:
        worst = min(risk.stresses, key=lambda s: s.portfolio_return)
        out.append(f"Stress : scénario le plus défavorable « {worst.name} », "
                   f"{_pct(worst.portfolio_return)} soit "
                   f"{_fcfa(worst.loss(req.capital))} de perte sur le capital analysé.")
    need = MIN_OBS.get(req.frequency)
    if need and rep.n_obs < need:
        out.append(f"Données : {rep.n_obs} observations {req.frequency.label.lower()}s, "
                   f"moins que les {need} recommandées : les estimations sont fragiles.")
    if not rf_doc:
        out.append("Paramétrage : taux sans risque non documenté ; ratio de Sharpe et "
                   "portefeuille de Sharpe maximal non calculés.")
    elif sharpe is not None and sharpe < 0:
        out.append("Rendement : rendement historique inférieur au taux sans risque "
                   "(Sharpe négatif) sur la période.")
    if not out:
        out.append("Aucun seuil d'alerte franchi sur les règles de contrôle appliquées.")
    return out


def build_report(db: Database, settings: Settings, req: ReportRequest) -> ReportBundle:
    if not req.weights:
        raise ACPOError("Aucune allocation à analyser.")
    risk = run_risk(db, settings, RiskRequest(
        weights=req.weights, capital=req.capital, frequency=req.frequency,
        cov_method=req.cov_method, horizon=req.horizon, benchmark=req.benchmark,
        uniform_shocks=tuple(req.uniform_shocks), market_shock=req.market_shock))
    rep = risk.report
    warnings = list(risk.warnings)
    try:
        rf: float | None = settings.require_risk_free()
    except ACPOError:
        rf = None
    sharpe = (rep.mean_annual - rf) / rep.vol_annual if rf is not None and rep.vol_annual > 0 \
        else None

    fr: FrontierOutcome | None = None
    if req.with_frontier:
        try:
            fr = run_frontier(db, settings, FrontierRequest(
                base=OptimizationRequest(capital=req.capital, frequency=req.frequency,
                                         cov_method=req.cov_method,
                                         symbols=list(risk.weights.index)),
                user_weights=dict(risk.weights), user_label=req.label))
            warnings.extend(fr.warnings)
        except (ACPOError, ValueError) as exc:
            warnings.append(f"Frontière efficiente non calculée : {exc}")

    w = risk.weights
    c = rep.contributions
    alloc = pd.DataFrame({
        "Société": [risk.names.get(str(s), str(s)) for s in w.index],
        "Secteur": [risk.sectors.get(str(s), "Non classé") for s in w.index],
        "Poids": w.to_numpy(),
        "Montant (FCFA)": w.to_numpy() * req.capital,
        "Bêta": [risk.betas.get(str(s)) for s in w.index],
        "Contribution au risque": c.loc[w.index, "contribution"].to_numpy(),
        "Part du risque": c.loc[w.index, "part_risque"].to_numpy(),
    }, index=pd.Index([str(s) for s in w.index], name="Symbole")).sort_values(
        "Poids", ascending=False)

    lv = {round(x.level, 4): x for x in rep.levels}
    v95, v99 = lv.get(0.95), lv.get(0.99)
    per = {Frequency.DAILY: "séance", Frequency.WEEKLY: "semaine",
           Frequency.MONTHLY: "mois"}[req.frequency]
    risk_levels = pd.DataFrame([
        {"Niveau": f"{x.level * 100:.0f} %", "Horizon": f"1 {per}",
         "VaR historique": x.var_hist, "CVaR historique": x.cvar_hist,
         "VaR normale": x.var_normal, "CVaR normale": x.cvar_normal,
         "VaR Cornish-Fisher": x.var_cornish_fisher} for x in rep.levels] + [
        {"Niveau": f"{x.level * 100:.0f} %", "Horizon": f"{rep.horizon} {per}s",
         "VaR historique": x.var_hist, "CVaR historique": x.cvar_hist,
         "VaR normale": x.var_normal, "CVaR normale": x.cvar_normal,
         "VaR Cornish-Fisher": x.var_cornish_fisher} for x in rep.horizon_levels])

    metrics: list[tuple[str, float | None, str]] = [
        ("Capital analysé", req.capital, "fcfa"),
        ("Nombre de titres", float(len(w)), "int"),
        ("Rendement annualisé (historique)", rep.mean_annual, "pct"),
        ("Volatilité annualisée", rep.vol_annual, "pct"),
        ("Ratio de Sharpe", sharpe, "num"),
        ("VaR historique 95 %", v95.var_hist if v95 else None, "pct"),
        ("CVaR historique 95 %", v95.cvar_hist if v95 else None, "pct"),
        ("VaR historique 99 %", v99.var_hist if v99 else None, "pct"),
        ("CVaR historique 99 %", v99.cvar_hist if v99 else None, "pct"),
        ("Perte maximale (drawdown)", rep.max_drawdown, "pct"),
        ("Asymétrie (skewness)", rep.skewness, "num"),
        ("Excès d'aplatissement (kurtosis)", rep.excess_kurtosis, "num"),
        ("Nombre effectif de titres (1/HHI)", rep.effective_n, "num"),
        ("Concentration sectorielle (HHI)", rep.sector_hhi, "num"),
    ]
    stresses = pd.DataFrame([{"Scénario": s.name, "Description": s.description,
                              "Rendement du portefeuille": s.portfolio_return,
                              "Perte (FCFA)": s.loss(req.capital)} for s in risk.stresses])

    frontier_table = frontier_points = None
    if fr is not None:
        t = fr.frontier.table()
        frontier_table = t[t["optimal"]].drop(columns=["optimal"]).reset_index(drop=True)
        pts = []
        mv = fr.frontier.min_variance
        if mv.is_optimal:
            pts.append(("Variance minimale", mv.volatility, mv.expected_return))
        ms = fr.frontier.max_sharpe
        if ms is not None and ms.is_optimal:
            pts.append(("Sharpe maximal", ms.volatility, ms.expected_return))
        if fr.user is not None:
            pts.append((req.label, fr.user.volatility, fr.user.expected_return))
        pts.extend((p.label, p.volatility, p.expected_return) for p in fr.comparisons)
        frontier_points = pd.DataFrame(pts, columns=["Portefeuille", "Volatilité",
                                                     "Rendement espéré"])

    pr = rep.portfolio_returns
    data_used = [
        f"Période : du {rep.start.strftime('%d/%m/%Y')} au {rep.end.strftime('%d/%m/%Y')}, "
        f"{rep.n_obs} rendements {req.frequency.label.lower()}s "
        f"({rep.periods_per_year:.1f} périodes par an mesurées).".replace(".", ",", 1),
        f"Titres analysés : {', '.join(alloc.index)}.",
        f"Matrice de covariance : {req.cov_method.value}.",
        f"Indice de référence pour le bêta : {req.benchmark or 'aucun'}.",
        "Source des cours : base ACPO (cours validés uniquement ; chaque observation porte "
        "sa date, sa source et son statut de validation).",
    ]
    if fr is not None:
        data_used.extend(fr.problem.basis)
    if settings.data_mode is DataMode.DEMO:
        data_used.insert(0, "MODE DÉMONSTRATION : toutes les données de ce rapport sont "
                            "FICTIVES et ne décrivent aucune société réelle.")

    rfx = settings.risk_free
    hyp = [
        f"Provenance de l'allocation : {req.source}",
        f"Capital de référence : {_fcfa(req.capital)}.",
        ("Taux sans risque : " + _pct(rfx.annual_rate) + f" (au {rfx.as_of:%d/%m/%Y}, "
         f"source : {rfx.source})") if rf is not None and rfx.annual_rate is not None
        and rfx.as_of is not None else "Taux sans risque : non documenté.",
        "Vente à découvert et effet de levier : exclus de la frontière efficiente.",
        "Chocs de stress uniformes : " + ", ".join(_pct(x) for x in req.uniform_shocks)
        + (f" ; choc de marché : {_pct(req.market_shock)} transmis par le bêta."
           if req.market_shock is not None and req.benchmark else "."),
    ]
    hyp.extend(rep.notes)

    presentation = [
        ("Portefeuille", req.label),
        ("Provenance", req.source),
        ("Capital de référence", _fcfa(req.capital)),
        ("Nombre de titres", str(len(w))),
        ("Période d'estimation", f"{rep.start:%d/%m/%Y} – {rep.end:%d/%m/%Y}"),
        ("Fréquence", req.frequency.label),
        ("Date du rapport", datetime.now().strftime("%d/%m/%Y %H:%M")),
        ("Logiciel", f"ANNE CAPITAL PORTFOLIO OPTIMIZER v{__version__}"),
    ]
    if fr is not None and fr.frontier.rejected:
        warnings.append(f"{len(fr.frontier.rejected)} point(s) de la grille de la frontière "
                        "écartés : solveur non convergé ou contraintes non vérifiées.")

    return ReportBundle(
        request=req, created=datetime.now(), demo=settings.data_mode is DataMode.DEMO,
        presentation=presentation, metrics=metrics, allocation=alloc,
        risk_levels=risk_levels, sectors=rep.sector_weights.sort_values(ascending=False),
        correlation=risk.returns[list(w.index)].corr(), stresses=stresses, data_used=data_used,
        hypotheses=hyp, methodology=list(METHODOLOGY),
        recommendations=_recommendations(risk, fr, req, sharpe, rf is not None),
        limits=list(MODEL_LIMITS), warnings=warnings, portfolio_returns=pr,
        frontier_table=frontier_table, frontier_points=frontier_points,
        corr_sensitivity=risk.correlation,
        extras={"frontier": fr, "risk": risk})
