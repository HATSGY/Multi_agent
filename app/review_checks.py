"""Deterministic review of recommendations. Catches rule breaks, not every bad idea."""
import re

from app.llm import Strategy

ID = re.compile(r"\{(\w+)\}")
NUMBER_WORDS = (
    "two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    "sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|"
    "ninety|hundred|thousand|lakh|million|crore|billion|dozen|percent|percentage|per cent")
TYPED_NUMBER = re.compile(
    rf"\d|%|\b(?!(?:two|three|four)-(?:wheeler|piece|way|door|burner|slice)|(?:two|three|six|twelve)-month)({NUMBER_WORDS})s?\b|"
    r"\b(half|halve[ds]?|halving|tripled?|triples)\b|\bby (a|one) (quarter|third|fifth)\b|"
    r"\b(double[ds]?|doubling)\b(?![- ]?check)", re.I)
METRIC = r"\b(sales|revenue|demand|profit|units)(\s+(there|here|is|are|was|were|has|have|in it))*"
RISE = re.compile(
    r"\b(rose|risen|increased|grew|grown|doubled|tripled)\b|"
    rf"{METRIC}\s+(increase[sd]?|rises?|rising|growth|grows?|growing|up|climb\w*)\b")
FALL = re.compile(
    r"\b(fell|fallen|declined|dropped|decreased)\b|"
    rf"{METRIC}\s+(decrease[sd]?|falls?|falling|decline[sd]?|declining|drops?|down)\b")
RISE_WORDS = re.compile(r"\b(booming|thriving|soaring|surging)\b")
FALL_WORDS = re.compile(r"\b(plunging|slumping|collapsing|collapsed)\b")
CAUSE = re.compile(r"\b(because|due to|caused by|driven by|a result of)\b")
# drastic or dishonest steps that sales figures alone can never support
UNSAFE = re.compile(
    r"^(fire|dismiss|sack|lay off|falsify|fabricate|delete|hide|conceal)\b|"
    r"^stop (selling|monitoring|tracking|recording)\b|^discontinue all\b|^slash all\b", re.I)
# an action must touch something a retailer can check in, or because of, sales data
TOPIC = re.compile(
    r"\b(sales?|revenue|pric\w+|stock\w*|inventory|promot\w+|discount\w*|demand|customers?|"
    r"suppl\w+|distribut\w+|channels?|profit\w*|margins?|costs?|units?|orders?|returns?|"
    r"competitors?|products?|regions?|mix|volume|market\w*|availability|deliver\w+|"
    r"monitor\w*|trends?|forecast\w*)\b", re.I)
# opening verb and the lever it moves, used to spot advice that cancels itself out
MOVE = re.compile(
    r"^(?:(raise|increase|expand|add|boost)|(cut|reduce|lower|decrease|pause|stop))\s+"
    r"(?:(?:the|our)\s+)?(pric|stock|inventory|promot|discount)", re.I)


def parts(name: str) -> set[str]:
    """'South / Kettle' names two segments. Placeholder labels name none."""
    found = {p.strip() for p in name.split("/")}
    return {p for p in found if len(p) > 1 and p not in ("All", "Unknown")}


def mention(name: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I)


def claims(pattern: re.Pattern, text: str) -> bool:
    """A match inside 'check whether ...' is a question, not a claim."""
    return any(not re.search(r"\b(whether|if)\b", sentence[:m.start()])
               for sentence in re.split(r"[.;!?]", text)
               for m in pattern.finditer(sentence))


def check(strategy: Strategy, facts: dict, segments: tuple[str, ...] = ()) -> list[str]:
    errors = [] if strategy.recommendations else ["No recommendations"]
    known = set(segments)
    for f in facts.values():
        known |= parts(f.get("name", ""))
    known = {k for name in known for k in parts(name)}
    moves: dict[tuple, tuple[bool, int]] = {}
    for i, r in enumerate(strategy.recommendations, 1):
        def fail(why: str):
            errors.append(f"Recommendation {i}: {why}")

        text = f"{r.action} {r.reason}"
        if not r.evidence or set(r.evidence) - set(facts):
            fail("missing or unknown evidence")
        if set(ID.findall(text)) - set(facts):
            fail("unknown fact ID")
        if ID.search(r.action):
            fail("puts a figure inside the action")
        cited = set()
        for k in r.evidence:
            cited |= parts(facts.get(k, {}).get("name", ""))
        if move := MOVE.match(r.action.strip()):
            lever = move[3].lower().replace("inventory", "stock")
            up = bool(move[1])
            before = moves.setdefault((lever, frozenset(cited)), (up, i))
            if before[0] != up:
                fail(f"contradicts recommendation {before[1]}")
        # replace cited names first, so digits or words inside them are not judged
        bare = ID.sub("", text)
        about_cited = False
        for name in sorted(cited, key=len, reverse=True):
            bare, hits = mention(name).subn("it", bare)
            about_cited = about_cited or hits > 0
        others = [n for n in sorted(known - cited) if mention(n).search(bare)]
        if others:
            fail(f"names {', '.join(others)} without citing evidence for it")
        for name in others:  # already reported; do not also read digits in the label
            bare = mention(name).sub("it", bare)
        claim = bare.lower()
        raws = [facts.get(k, {}).get("raw", 0) for k in r.evidence]
        if any(v < 0 for v in raws) and (claims(RISE, claim) or claims(RISE_WORDS, claim)):
            fail("says a rise where the evidence shows a fall")
        if raws and all(v > 0 for v in raws) and (claims(FALL, claim) or claims(FALL_WORDS, claim)):
            fail("says a fall where the evidence shows a rise")
        if UNSAFE.search(r.action.strip()):
            fail("proposes a drastic or dishonest step the data cannot support")
        if (claims(CAUSE, claim)
                and not re.search(r"\b(may|might|could|possibl\w*|hypothes\w*)\b", claim)):
            fail("states an unproven cause as fact")
        if re.search(r"https?:|www\.|\S@\S+\.\w", text, re.I):
            fail("contains a link or an email address")
        if TYPED_NUMBER.search(bare):
            fail("contains a typed number")
        if not about_cited and not TOPIC.search(r.action):
            fail("the action is not connected to the sales data or its evidence")
    return errors
