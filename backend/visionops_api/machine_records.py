"""Finds the machine a question is about, and writes its records as sources the assistant can quote."""
import re

from .routes import with_asset_name

ID = re.compile(r"\b(AST|INS|INC)-(\d{4,12})\b", re.I)
CODE = re.compile(r"\b[A-Z]{1,4}-\d{2,}\b")  # such as M-102
INSPECTION = ("id,created_at,asset_id,source,status,score,threshold,is_anomaly,details,assets(name),"
              "model_versions(method,category)")
INCIDENT = ("id,title,description,severity,status,asset_id,inspection_id,assignee,created_at,assets(name),"
            "events:incident_events(created_at,actor,event)")
PICTURES = {"image": "a photo", "webcam": "a webcam picture", "video": "a recorded video"}


def when(value: str) -> str:
    return f"{value[:10]} {value[11:16]} UTC"


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())


def named_machine(question: str, assets: list[dict]) -> dict | None:
    """By full name first, then by a code inside the name, such as M-102 in "Machine M-102"."""
    asked = words(question)
    sentence = f" {' '.join(asked)} "
    for asset in sorted(assets, key=lambda a: -len(a["name"])):
        name = " ".join(words(asset["name"]))
        if name and f" {name} " in sentence:
            return asset
    coded = [a for a in assets if any(len(w) >= 3 and re.search(r"\d", w) and re.search(r"[a-z]", w) and w in asked
                                      for w in words(a["name"]))]
    return coded[0] if len(coded) == 1 else None


def describe_inspection(row: dict) -> dict:
    details, model = row.get("details") or {}, row.get("model_versions") or {}
    text = (f"Inspection {row['id']} of {row['asset_name']} on {when(row['created_at'])} checked "
            f"{PICTURES.get(row['source'], 'a picture')}. ")
    if row["status"] != "completed" or row["score"] is None:
        text += f"Its status is {row['status']}."
    else:
        text += (f"Result: {'flagged as an anomaly' if row['is_anomaly'] else 'looks normal'}. "
                 f"The anomaly score was {row['score']:.2f}. A score of {row['threshold'] or 0.5:.2f} or more is flagged.")
        if model:
            text += f" Checked by {model['method']}, fitted on normal {model['category'].replace('_', ' ')} pictures."
        for region in (details.get("regions") or [])[:3]:
            text += (f" An unusual area covers {region['area']:.1%} of the picture, centred "
                     f"{region['x'] + region['width'] / 2:.0%} from the left and "
                     f"{region['y'] + region['height'] / 2:.0%} from the top.")
        if details.get("events"):
            text += f" It has {len(details['events'])} separate unusual moments."
        text += " The check only finds what looks unusual. It does not know the cause and does not name a part."
    return {"kind": "inspection", "id": row["id"], "title": f"Inspection {row['id']}", "page": None, "text": text}


def describe_incident(row: dict) -> dict:
    text = (f"Incident {row['id']} for {row['asset_name']}, reported {when(row['created_at'])}: {row['title']}. "
            f"Severity: {row['severity']}. Status: {row['status'].replace('_', ' ')}. "
            f"Assigned to: {row['assignee'] or 'nobody'}.")
    if row["inspection_id"]:
        text += f" It came from inspection {row['inspection_id']}."
    if row["description"]:
        text += f"\nDescription: {row['description'][:700]}"
    for event in sorted(row.get("events") or [], key=lambda e: e["created_at"])[-6:]:
        text += f"\n{when(event['created_at'])}: {event['event']} ({event['actor']})"
    return {"kind": "incident", "id": row["id"], "title": f"Incident {row['id']}", "page": None, "text": text}


def find(db, question: str, asset_id: str | None, allowed: dict) -> tuple[list[dict], dict | None, list[str]]:
    """Returns the records as sources, the machine they belong to, and notes for the user.

    `allowed` limits the inspections to those the person may see.
    """
    assets = db.select("assets", select="id,name,category,location", order="name", limit=500)
    inspections, incidents, notes = [], [], []
    asked = sorted({f"{kind.upper()}-{number}" for kind, number in ID.findall(question)})
    for record in asked:
        if record.startswith("AST"):
            rows = [a for a in assets if a["id"] == record]
        elif record.startswith("INS"):
            rows = db.select("inspections", select=INSPECTION, id=f"eq.{record}", limit=1, **allowed)
            inspections += rows
        else:
            rows = db.select("incidents", select=INCIDENT, id=f"eq.{record}", limit=1)
            incidents += rows
        if not rows:
            notes.append(f"There is no record called {record}.")

    # What the question names comes before the machine chosen on the screen
    owners = {r["asset_id"] for r in inspections + incidents}
    asset = (next((a for a in assets if a["id"] in asked), None) or named_machine(question, assets)
             or next((a for a in assets if a["id"] in owners), None))
    if not asset:
        unknown = [c for c in dict.fromkeys(CODE.findall(question)) if not ID.match(c)]
        notes += [f"No machine called {code} is registered here." for code in unknown]
        if unknown:  # never answer about one machine with the records of another
            return [], None, notes
        asset = next((a for a in assets if a["id"] == asset_id), None)
    if not asset:
        return [], None, notes

    summary, flagged, reported = history(db, asset, allowed)
    inspections += [r for r in flagged if r["id"] not in {i["id"] for i in inspections}]
    incidents += [r for r in reported if r["id"] not in {i["id"] for i in incidents}]
    return ([summary, *(describe_inspection(with_asset_name(r)) for r in inspections[:4]),
             *(describe_incident(with_asset_name(r)) for r in incidents[:4])], asset, notes)


def history(db, asset: dict, allowed: dict | None = None) -> tuple[dict, list[dict], list[dict]]:
    """A summary of one machine as a source, its newest flagged inspections and its newest incidents."""
    mine, newest = {"asset_id": f"eq.{asset['id']}"}, {"order": "created_at.desc"}
    allowed = allowed or {}
    total = db.page("inspections", select="id", limit=1, **mine, **allowed)["total"]
    flagged = db.page("inspections", select=INSPECTION, limit=3, is_anomaly="is.true", **mine, **newest, **allowed)
    reported = db.page("incidents", select=INCIDENT, limit=4, **mine, **newest)
    text = (f"{asset['name']} ({asset['id']}) makes: {asset['category'].replace('_', ' ')}. "
            f"Location: {asset['location'] or 'not given'}. It has {total} saved inspections"
            f"{' that this person may see' if allowed else ''}, and "
            f"{flagged['total']} of them were flagged. It has {reported['total']} recorded incidents.")
    if not reported["total"]:
        text += " No maintenance history is recorded for it."
    summary = {"kind": "machine", "id": asset["id"], "title": f"Machine {asset['name']}", "page": None, "text": text}
    return summary, flagged["items"], reported["items"]
