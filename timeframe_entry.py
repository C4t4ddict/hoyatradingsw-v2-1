"""Entry-only context. All timestamps are UTC milliseconds."""
import math
from statistics import mean

from range_signal import BAR

HISTORY = 7*96


def validate(rows, end):
    if len(rows) != HISTORY or end % BAR:
        raise ValueError("incomplete context")
    for i, (ts, o, h, low, c, volume) in enumerate(rows):
        if (ts != end-(HISTORY-i)*BAR or not all(map(math.isfinite,(o,h,low,c,volume)))
                or not 0 < low <= min(o,c) <= max(o,c) <= h or volume <= 0):
            raise ValueError("invalid closed history")


def completed(rows, end, width, count):
    """Use complete UTC buckets only, oldest first."""
    right = len(rows) - (end//BAR) % width
    for i in range(right-count*width, right, width):
        chunk = rows[i:i+width]
        yield chunk[0][1], max(x[2] for x in chunk), min(x[3] for x in chunk), chunk[-1][4]


def context(rows, end, side):
    validate(rows, end)
    if side not in (-1,1):
        raise ValueError("invalid side")
    daily = list(completed(rows,end,96,3))
    four = list(completed(rows,end,16,3))
    hours = list(completed(rows,end,4,24))
    day_move = daily[-1][3]/daily[0][0]-1
    four_move = four[-1][3]/four[0][0]-1
    support = min(x[2] for x in hours)
    resistance = max(x[1] for x in hours)
    level = resistance if side == 1 else support
    space = side*(level-rows[-1][4])
    conflict = day_move*side < 0 and four_move*side < 0
    blocked = 0 <= space < mean(x[1]-x[2] for x in hours)/4
    return dict(day_move=day_move, four_move=four_move, support=support,
                resistance=resistance, conflict=conflict, blocked=blocked,
                trend_ok=not (conflict or blocked))


def forecast(rows, side):
    """Forecast raw price excursions. Outcome blocks never cross the decision time."""
    from statistics import median

    blocks = [rows[i:i+16] for i in range(0, HISTORY, 16)]

    def features(block):
        start = block[0][1]
        span = max(x[2] for x in block)-min(x[3] for x in block)
        return block[-1][4]/start-1, span/start

    move, span = features(blocks[-1])
    paths = []
    for block, outcome in zip(blocks, blocks[1:]):
        past_move, past_span = features(block)
        distance = abs(move-past_move)+abs(span-past_span)
        returns = [side*(price/outcome[0][1]-1) for row in outcome for price in row[2:4]]
        paths.append((distance, -min(returns), max(returns)))
    nearest = sorted(paths, key=lambda x:x[0])[:12]
    mae = median(x[1] for x in nearest)
    mfe = median(x[2] for x in nearest)
    return dict(mae=mae, mfe=mfe, path_ok=mfe >= mae)
