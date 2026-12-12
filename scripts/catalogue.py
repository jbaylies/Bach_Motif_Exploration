"""Inventory every input, then select a single edition per numeric BWV before detection."""

from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESULTS = ROOT / "results"
CATALOGUE = DATA / "bwv.csv"
SNAPSHOT = "053969018fdbcbddb0ca1bbb5a14ad947bfccdfba7bdb8b8f199836df882e09a"
# Original references retained in the catalogue. Variants and Anh. never add to the denominator.
RENAMED = {205: 1121, 159: 1165, 2: 1137}
FRAGMENTS = {
    50,
    75,
    188,
    190,
    193,
    200,
    216,
    217,
    224,
    573,
    598,
    668,
    823,
    824,
    837,
    906,
    960,
    991,
    1032,
    1045,
    1059,
    1080,
    1137,
    1169,
}


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def snapshot():
    path = DATA / "raw/audit/works.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(
            urllib.request.urlopen("https://bachdatabase.com/data/works.json", timeout=60).read()
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != SNAPSHOT:
        raise ValueError("The reference catalogue changed. Review before replacing the committed index.")
    rows = json.loads(path.read_text())["works"]
    fields = ("bwv", "title", "genre", "authenticity", "source_url", "licence", "credit")
    write_csv(CATALOGUE, [{k: r.get(k) for k in fields} for r in rows])


def chorale(index):
    directory = DATA / "kern/bach-370-chorales"
    text = (directory / f"chor{index:03}.krn").read_text(encoding="latin-1")
    ref = re.search(r"^!!!SCT: BWV (.+)$", text, re.M)
    if not ref:
        # Six duplicated settings have an ONB reference instead of an SCT.
        return chorale(int(re.search(r"^!!!ONB: Same as \D*(\d+)", text, re.M)[1]))
    return ref[1]


def original(path):
    """Return BWV, movement/section, edition and the evidence behind the assignment."""
    name = path.stem.lower()
    folder = path.parent.name
    if "chorales" in folder:
        idx = int(name[4:] if name.startswith("chor") else name[:2])
        ref = chorale(idx)
        number = int(re.match(r"\d+", ref)[0])
        return (
            number,
            ref.split("/", 1)[1] if "/" in ref else "whole",
            "chorales",
            "Riemenschneider / SCT " + ref,
        )
    if folder == "brandenburg":
        return int(name[3:7]), str(ord(name[-1]) - 96), "brandenburg", "CCARH score order"
    if folder in ("art-of-the-fugue", "bach-musical-offering"):
        return (1080 if folder.startswith("art") else 1079), name.split("-")[1], folder, "score sequence"
    if "bachcentral" in path.parts:
        n, part = central(folder, name)
        return n, part, "bachcentral", "Bach Central index / incipit" if n else "No reliable BWV match"
    category = path.parts[path.parts.index("jsbach_net") + 1]
    return dave(category, name, folder) + (category, "jsbach.net series / filename")


def central(folder, s):
    digits = re.search(r"\d+", s)
    n = int(digits[0]) if digits else 0
    if folder == "aof":
        return 1080, {
            "reg1": "1",
            "reg2": "2",
            "inver1": "3",
            "inver2": "4",
            "cnt1": "5",
            "cnt2": "6",
            "cnt3": "7",
            "tri1": "8",
            "dou1": "9",
            "dou2": "10",
            "tri2": "11",
            "unfin": "19",
        }.get(s, s)
    if folder == "brandenb":
        return 1045 + int(s[5]), s[6:] or "whole"
    if folder == "cantatas":
        return 147, "Jesu, Joy of Man’s Desiring (chorale)"
    if folder == "cellosui":
        return 1006 + n, s[2:]
    if folder == "fugues":
        return (542, "fugue") if s == "fuguegm" else (None, "Fugue in C minor")
    if folder == "gold":
        return 988, ("whole" if s == "goldberg" else f"variation {n}" if n else "aria")
    if folder in ("invent", "sinfon"):
        return (771 if folder == "invent" else 786) + n, "whole"
    if folder == "organcho":
        return 768, "variation " + str(ord(s[-1]) - 97) if s[-1] != "a" else "chorale"
    if folder == "organ":
        if s.startswith("catech"):
            return 768, f"variation {n}" if n else "chorale"
        if s.startswith("trio"):
            return 527, str(ord(s[-1]) - 96)
        if s.startswith("prefug"):
            return 552 + n, "whole"
        return {
            "orgel19": 617,
            "passac": 582,
            "schub5": 649,
            "schub6": 650,
            "toccata1": 565,
            "toccata2": 565,
        }[s], "whole"
    if folder == "partitas":
        return 824 + n, s[:-1]
    if folder == "suites":
        return 1068, "Air"
    if folder.startswith("wtcbk"):
        return (845 if folder == "wtcbki" else 869) + n, "prelude" if s.startswith("pre") else "fugue"
    raise ValueError((folder, s))


def dave(category, s, folder):
    if category == "artoffugue":
        return 1080, s.split("c")[-1]
    if category == "brandenburg1":
        return 1046, s[6:].lstrip("_")
    if category == "mass_in_b":
        return 232, s[-2:]
    if category == "musicaloffering":
        return 1079, s.split("-")[1]
    if category == "goldbergvariations" and s.startswith("988-"):
        return 988, s[4:]
    if category == "orchestralsuites":
        return int(folder[3:]), s
    if category == "violin_sonatas":
        return int(folder[3:]), str(ord(s[-1]) - 96)
    if category in ("solo_violin", "solo_flute", "solo_cello") or s.startswith(("997-", "pfa-")):
        prefix, part = s.split("-")
        base = {"fp": 1013, "997": 997, "pfa": 998}.get(prefix)
        if not base:
            num = int(prefix[2])
            base = 1006 + num if prefix.startswith("cs") else 999 + num * 2 + int(prefix.startswith("vp"))
        return base, part
    if s in ("jsb212sf", "bwv29sin"):
        return (212, "sinfonia") if s.startswith("jsb") else (29, "sinfonia")
    match = re.search(r"(?:bwv_?|bjs)(\d+)(.*)", s)
    n, suffix = int(match[1]), match[2]
    if category in ("christmasoratorio", "english_suites", "chambermusic", "concertos") and suffix:
        return n, str(ord(suffix) - 96)
    if suffix == "sc":
        return n, "whole"
    if suffix in ("p", "f"):
        return n, "prelude" if suffix == "p" else "fugue"
    if s in ("bwv906a", "bwv906b", "bwv971a"):
        return n, "1" if s.endswith("a") else "2"
    return n, suffix.lstrip("_-") or "whole"


def archive(name):
    if name.startswith("BWV_1046a_"):
        return 1071, name[10:], "BWV 1046a"
    if name.startswith("BWV_Anh_"):
        n = int(name[8:])
        return RENAMED.get(n), "whole", f"BWV Anh. {n}"
    number, suffix = int(name[4:8]), name[8:]
    return number, suffix.lstrip("_-") or "whole", "BWV " + str(number) + re.match("[a-zA-Z]*", suffix)[0]


def archive_primary(n, name, has_whole):
    """Choose one main reading, dropping alternate endings, parts and reconstructions."""
    if name.startswith("BWV_Anh_"):
        return True
    s = name[8:]
    if has_whole:
        return not s
    if n == 199:
        return s.startswith("_Leipzig_")
    if n == 248:
        return s.startswith("-")
    if n == 525:
        return s.endswith("_1") and s.startswith("_")
    if n == 148 and s.startswith("_05"):
        return s.endswith("_NBA")
    if n == 244:
        return s.startswith("_") and s != "_34v"
    if n == 1079:
        return s.startswith("_") and not re.search("09(a2|b[12])", s)
    if n in (1, 6, 8, 9, 10, 13, 17, 19, 166, 172, 1068) and s.endswith("_2") and s.count("_") > 1:
        return False
    return bool(re.fullmatch(r"_\d+(?:[_-]\d+)*", s))


def natural(s):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s)]


def inventory():
    files = []
    for key in ("manifest", "kern_manifest"):
        for rel in json.loads((DATA / f"{key}.json").read_text())["files"]:
            n, movement, edition, evidence = original(Path(rel))
            files.append(entry(rel, n, movement, edition, evidence))
    for row in read_csv(DATA / "tobis.csv"):
        name = Path(row["url"]).name
        n, part, reference = archive(Path(name).stem)
        files.append(entry("data/raw/tobis/" + name, n, part, "tobis", reference, row))
    return files


def entry(rel, n, part, edition, evidence, source=None):
    path = ROOT / rel
    sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
    if source and source.get("sha256") and sha != source["sha256"]:
        raise ValueError(f"Restore the pinned archive with download_archive.py: {path}")
    if not source:
        if "bachcentral" in path.parts:
            url = "http://www.bachcentral.com/"
        elif "jsbach_net" in path.parts:
            url = "http://www.jsbach.net/midi/"
        elif edition == "brandenburg":
            url = "https://github.com/musedata/humdrum-bach-brandenburg"
        else:
            url = "https://github.com/craigsapp/" + path.parent.name
    else:
        url = source["source"]
    return dict(
        file=rel,
        bwv=n,
        movement=part,
        edition=edition,
        reference=evidence,
        sha256=sha,
        source=url,
        decision="",
        order="",
        duplicate_of="",
    )


def select(n, group):
    """Prefer complete sets over isolated extracts. Never mix editions of one work."""

    def subset(edition):
        return [r for r in group if r["edition"] == edition and r["sha256"]]

    kern = [r for r in group if r["file"].endswith(".krn") and r["sha256"]]
    if 250 <= n <= 438 and kern:
        return kern[:1]
    if n == 1080:
        return kern
    # Coherent, separately encoded sequences in the original corpus.
    sets = [
        (806, 811, "english_suites", [10, 8, 8, 7, 7, 8]),
        (1001, 1006, "solo_violin", [4, 8, 4, 5, 4, 6]),
        (1007, 1012, "solo_cello", [6] * 6),
        (1013, 1013, "solo_flute", [4]),
        (1014, 1019, "violin_sonatas", [4, 4, 4, 4, 4, 5]),
    ]
    for lo, hi, edition, expected in sets:
        if lo <= n <= hi:
            items = subset(edition)
            by_part = {r["movement"]: r for r in reversed(items)}
            if len(by_part) == expected[n - lo]:
                return sorted(by_part.values(), key=lambda r: natural(r["movement"]))
    if 846 <= n <= 854 or 870 <= n <= 878:
        items = subset("bachcentral")
        if {r["movement"] for r in items} == {"prelude", "fugue"}:
            return sorted(items, key=lambda r: r["movement"] != "prelude")
    if n == 988:
        items = {
            r["movement"]: r for r in reversed(subset("goldbergvariations")) if r["movement"] != "whole"
        }
        if len(items) == 31:
            return sorted(items.values(), key=lambda r: r["movement"])
    items = subset("tobis")
    whole = any(r["movement"] == "whole" for r in items)
    main = [r for r in items if archive_primary(n, Path(r["file"]).stem, whole)]
    if main:
        return sorted(main, key=lambda r: natural(r["movement"]))
    return kern or [r for r in group if r["sha256"] and r["movement"] == "whole"][:1]


def coverage_status(n, group, chosen, attribution):
    if 1129 <= n <= 1134:
        return "theory"
    if not group:
        return "lost" if attribution == "lost" or n in (247, 1142, 1143) else "missing"
    if n in FRAGMENTS:
        return "partial"
    if all(r["edition"] != "tobis" for r in group):
        if n in (29, 147, 542, 1052, 1079):
            return "partial"
        if n in (525, 527, 529, 530, 768, 997, 998, 1031, 1041, 1066, 1067, 1068, 1069):
            return "complete set"
    if n < 250 and all(r["edition"] == "chorales" for r in group):
        return "partial"
    if not chosen:
        return "partial" if any(r["edition"] == "chorales" for r in group) else "unverified"
    if chosen[0]["edition"] == "tobis" or 250 <= n <= 438 or 1046 <= n <= 1051:
        return "complete set"
    if len(chosen) > 1 or chosen[0]["movement"] == "whole":
        return "complete set"
    return "unverified"


def audit():
    rows = inventory()
    by_number = defaultdict(list)
    for r in rows:
        if not r["sha256"]:
            raise FileNotFoundError(r["file"])
        by_number[r["bwv"]].append(r)
    catalogue = read_csv(CATALOGUE)
    index = {int(r["bwv"][4:]): r for r in catalogue if r["bwv"][4:].isdigit()}
    if set(index) != set(range(1, 1180)) or set(by_number) - set(index) - {None}:
        raise ValueError("Check the BWV index and input mappings")
    coverage, selected = [], []
    for n, meta in sorted(index.items()):
        group = by_number[n]
        old = [r for r in group if r["edition"] != "tobis"]
        chosen = select(n, group)
        auth = meta["authenticity"]
        status = coverage_status(n, group, chosen, auth)
        eligible = chosen if auth == "authentic" else []
        for pos, r in enumerate(eligible, 1):
            r.update(decision="selected", order=pos)
            selected.append(r)
        for r in group:
            if not r["decision"]:
                r["decision"] = (
                    "attribution excluded" if auth != "authentic" else "alternate edition or overlap"
                )
        coverage.append(
            dict(
                bwv=meta["bwv"],
                title=meta["title"],
                authenticity=auth,
                original=coverage_status(n, old, select(n, old), auth),
                status=status,
                original_files=len(old),
                files=len(group),
                distinct_files=len({r["sha256"] for r in group}),
                editions=len({(r["edition"], Path(r["file"]).suffix) for r in group}),
                selected_files=len(eligible),
                edition=eligible[0]["edition"] if eligible else "",
                sections=" | ".join(r["movement"] for r in eligible),
            )
        )
    for r in by_number[None]:
        r["decision"] = "appendix" if r["edition"] == "tobis" else "unidentified"
    seen = {r["sha256"]: r["file"] for r in selected}
    if len(seen) != len(selected):
        raise ValueError("Selected the same score twice")
    for r in rows:
        first = seen.setdefault(r["sha256"], r["file"])
        if first != r["file"]:
            r.update(duplicate_of=first, decision="byte duplicate")
    RESULTS.mkdir(exist_ok=True)
    # Do not infer that a file for the root covers every version of it.
    references = defaultdict(list)
    for row in rows:
        references[row["reference"]].append(row["file"])
    versions = []
    for meta in catalogue:
        code = meta["bwv"]
        if code[4:].isdigit():
            continue
        files = references[code]
        versions.append(
            dict(
                bwv=code,
                title=meta["title"],
                authenticity=meta["authenticity"],
                evidence="explicit label" if files else "unconfirmed",
                files=" | ".join(files),
            )
        )
    write_csv(RESULTS / "versions_and_appendix.csv", versions)
    write_csv(RESULTS / "file_inventory.csv", rows)
    write_csv(RESULTS / "bwv_coverage.csv", coverage)
    return coverage, selected, rows


if __name__ == "__main__":
    audit()
