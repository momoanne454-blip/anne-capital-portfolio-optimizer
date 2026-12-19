"""Interprétation financière automatique, en français, des indicateurs d'un titre.

Les phrases décrivent ce que mesure chaque indicateur à partir des valeurs
calculées ; elles ne constituent pas une recommandation d'investissement. Les
seuils qualitatifs (ex. « volatilité élevée ») sont des repères usuels,
indiqués dans le texte, et non des normes.
"""

from __future__ import annotations

from acpo.quant.analysis import AnalysisResult, AssetMetrics


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100:+.{d}f} %".replace(".", ",").replace("+-", "-")


def upct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f} %".replace(".", ",")


def num(x: float, d: int = 2) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def interpret(m: AssetMetrics, res: AnalysisResult) -> list[tuple[str, str]]:
    """Liste (indicateur, interprétation)."""
    per = {"J": "séance", "S": "semaine", "M": "mois"}[res.frequency.value]
    out: list[tuple[str, str]] = []
    out.append(("Période", f"{m.n_obs} rendements par {per}, du {m.start:%d/%m/%Y} au "
                f"{m.end:%d/%m/%Y}."))
    out.append(("Rendement annualisé",
                f"{pct(m.mean_annual)} par an en moyenne arithmétique (moyenne par {per} "
                f"{pct(m.mean, 2)} × {num(res.annualization.periods_per_year, 1)}). C'est une "
                "moyenne historique, pas une prévision."))
    level = ("faible" if m.vol_annual < 0.15 else "modérée" if m.vol_annual < 0.30
             else "élevée")
    out.append(("Volatilité", f"{upct(m.vol_annual)} par an : volatilité {level} (repères "
                "usuels : < 15 % faible, 15–30 % modérée, > 30 % élevée)."))
    if m.sharpe is None:
        out.append(("Sharpe / Sortino", "Non calculés : renseignez un taux sans risque daté et "
                    "sourcé dans les Paramètres."))
    else:
        q = ("négatif : le titre a rapporté moins que le taux sans risque" if m.sharpe < 0
             else "inférieur à 0,5 : rémunération du risque faible" if m.sharpe < 0.5
             else "entre 0,5 et 1 : rémunération du risque correcte" if m.sharpe < 1
             else "supérieur à 1 : rémunération du risque élevée sur la période")
        out.append(("Ratio de Sharpe", f"{num(m.sharpe)} — {q}."))
        if m.sortino is not None:
            out.append(("Ratio de Sortino", f"{num(m.sortino)} — ne pénalise que les baisses "
                        "sous le taux sans risque ; supérieur au Sharpe quand les fortes "
                        "variations sont surtout des hausses."))
    if m.beta is not None:
        b = ("amplifie" if m.beta > 1.1 else "atténue" if 0 <= m.beta < 0.9
             else "évolue en sens inverse de" if m.beta < 0 else "suit à peu près")
        r2 = f" ; le marché explique {upct(m.r_squared or 0, 0)} de ses variations" \
            if m.r_squared is not None else ""
        out.append(("Bêta", f"{num(m.beta)} : le titre {b} les mouvements de "
                    f"l'indice {res.benchmark or ''}{r2}."))
    if m.alpha_annual is not None and m.alpha_pvalue is not None:
        sig = ("statistiquement significatif (p < 5 %)" if m.alpha_pvalue < 0.05
               else f"non significatif (p = {num(m.alpha_pvalue)}) : il peut s'expliquer par "
               "le hasard")
        out.append(("Alpha de Jensen", f"{pct(m.alpha_annual)} par an au-delà de ce que "
                    f"justifie son bêta, {sig}."))
    out.append(("Maximum drawdown", f"{pct(m.max_drawdown)} : plus forte baisse entre un plus "
                "haut et un plus bas sur la période."))
    out.append(("VaR historique", f"Une {per} sur 20, la perte a dépassé {upct(m.var95)} "
                f"(VaR 95 %) ; une sur 100, {upct(m.var99)} (VaR 99 %)."))
    out.append(("CVaR (Expected Shortfall)", f"Lors des 5 % pires {per}s, la perte moyenne "
                f"est de {upct(m.cvar95)} ; lors des 1 % pires, {upct(m.cvar99)}."))
    sk = ("les fortes baisses sont plus marquées que les fortes hausses" if m.skewness < -0.5
          else "les fortes hausses dominent" if m.skewness > 0.5
          else "distribution à peu près symétrique")
    out.append(("Skewness", f"{num(m.skewness)} : {sk}."))
    ku = ("queues épaisses : les variations extrêmes sont plus fréquentes que dans une loi "
          "normale, la VaR « normale » les sous-estimerait" if m.excess_kurtosis > 1
          else "queues proches d'une loi normale")
    out.append(("Kurtosis (excès)", f"{num(m.excess_kurtosis)} : {ku}."))
    out.append(("Performance cumulée", f"{pct(m.cumulative)} sur la période (hors dividendes "
                "si les cours ne sont pas ajustés)."))
    if m.zero_return_share > 0.3:
        out.append(("Liquidité", f"{upct(m.zero_return_share, 0)} des {per}s sans variation "
                    "de cours : titre peu échangé, volatilité et corrélations probablement "
                    "sous-estimées."))
    return out
