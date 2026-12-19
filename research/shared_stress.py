"""Three-coin control. Refit the shadow using only observations from each scenario."""
from research.exit_study import DEST, recent
from research.multi_compound import portfolio
from research.t10_study import STRESS, PathGate, load, save, simulate
from research.walk_stress import chain


def main():
    periods = load()
    periods.append(recent())
    rows = []
    for scenario in ("costly","deep","combined"):
        params = STRESS[scenario]
        previous = {}
        modes = ("T10","EdgeOnly","Trend","TrendSwing")
        curves = {k:[] for k in modes}
        for i,feeds in enumerate(periods):
            gates = {}
            for coin,bars in feeds.items():
                shadow = simulate(coin,bars,**params)["trades"]
                gates[coin] = PathGate(previous.get(coin,[])+shadow)
                previous[coin] = shadow
            if not i:
                continue
            for name in modes:
                curve,_,_,_ = portfolio(feeds,trend=name.startswith("Trend"),
                                         swing=name=="TrendSwing",
                                         gates=gates if name=="EdgeOnly" else None,**params)
                curves[name].append(curve)
        for name,series in curves.items():
            for period,values in [("3Y",series[:-1]),("91D",series[-1:])]:
                rows.append(dict(period=period,strategy=name,scenario=scenario,**chain(values)))
    DEST.mkdir(exist_ok=True)
    save(DEST/"stress.csv",rows)


if __name__=="__main__":
    main()
