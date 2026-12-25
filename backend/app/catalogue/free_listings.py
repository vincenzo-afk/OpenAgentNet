"""The services of the two free hubs as ordinary listings, so that the main search finds them too.

What a hub entry says was read by an editor on the provider's own pages; nothing is added to it here.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.catalogue.identity import github_repo
from app.catalogue.seed_data import SEED
from app.intel import free

SOURCE = "free-hub"
KIND = {"compute": "compute", "api": "providers"}
SHELF = {"GPU_COMPUTE": "GPU clouds", "GPU_NOTEBOOK": "Notebooks", "CPU_NOTEBOOK": "Notebooks", "SERVERLESS_COMPUTE": "Serverless GPU", "HPC_CLUSTER": "Supercomputers",
         "MODEL_TRAINING": "Distributed training", "DISTRIBUTED_COMPUTE": "Shared computers", "INFERENCE_HOSTING": "Inference platforms", "API_PROVIDER": "Model APIs",
         "MODEL_HOSTING": "Model hosting"}
AFTER_ASKING = ("APPLICATION_REQUIRED", "RESEARCH_ALLOCATION", "STUDENT_VERIFIED")
FOR_A_WHILE = ("TRIAL_CREDITS", "ONE_TIME_TRIAL")


def free_gpu(e: dict[str, Any]) -> str | None:
    """How somebody gets GPU time there without paying, as far as the entry says so."""
    if e["free_gpu"] is True and free._lasting(e):
        return "always"
    if "GPU" not in e["hardware"] or e["free_gpu"] is False:
        return None
    return "application" if e["access"] in AFTER_ASKING else "trial" if e["access"] in FOR_A_WHILE else None


def _record(entries: list[dict[str, Any]]) -> dict[str, Any]:
    first, attributes = entries[0], {}
    if how := next((h for e in entries if (h := free_gpu(e))), None):
        attributes["free_gpu"] = how
    if gpus := list(dict.fromkeys(g for e in entries for g in e["gpus"])):
        attributes["gpus"] = gpus
    lasting, paid = any(map(free._lasting, entries)), all(e["access"] == "PAID" for e in entries)
    offers = [e["free"] for e in entries if e["free"]]
    return {
        "name": first["name"], "resource_type": KIND[first["hub"]], "categories": [KIND[e["hub"]] for e in entries],
        "subcategories": list(dict.fromkeys(SHELF[t] for e in entries for t in e["types"] if t in SHELF)),
        "summary": " ".join([first["summary"], *offers[:1]]), "description": "\n".join(offers[1:]) or None, "publisher": first["provider"],
        "website_url": first["official_url"], "docs_url": first["docs_url"], "repo_url": first["official_url"] if github_repo(first["official_url"]) else None,
        "pricing": "free" if lasting else "paid" if paid else "unknown", "information_status": "official" if first["verified"] else "unverified",
        "attributes": attributes, "source": SOURCE, "source_id": first["slug"], "source_url": first["official_url"],
        "tags": [*(free.TYPES[t].lower() for e in entries for t in e["types"]), *(h.lower() for e in entries for h in e["hardware"]), free.ACCESS[first["access"]].lower()],
    }


def records() -> Iterator[dict[str, Any]]:
    """One listing per service that is open now; a service in both hubs is one listing. Those of the starter set only gain their facts."""
    ours = {free.normal_name(s["name"]): s for s in SEED if s["resource_type"] in KIND.values()}
    groups: dict[str, list[dict[str, Any]]] = {}
    for e in free.entries():
        # Programs for one's own computer are tools, and listed as such already.
        if e["status"] == "active" and not (set(e["types"]) == {"LOCAL_RUNTIME"} and not github_repo(e["official_url"])):
            groups.setdefault(free.normal_name(e["name"]), []).append(e)
    for name, entries in groups.items():
        entries.sort(key=lambda e: e["hub"] != "compute")
        record = _record(entries)
        if seed := ours.get(name):
            record = {**seed, "source": "editorial", "categories": list(dict.fromkeys([*seed["categories"], *record["categories"]])),
                      "attributes": {**record["attributes"], **seed["attributes"]}}
        yield record
