"""
Semantic Memory client for Starship crew.

This is the Python wrapper that all scripts, hooks, and crew members use
to talk to the semantic memory service. It handles querying, writing,
usage logging, and multi-collection search.

Usage:
    from memory.smem import query, query_all, write, stats

    # Query single collection
    results = query("what happened at the hackathon?")
    results = query("deployment patterns", collection="memory_xo", top_k=3)

    # Query across collections (ship + personal, merged by relevance)
    results = query_all("deployment patterns")

    # Write to memory
    write("Fixed the registry.json race condition by adding file locking",
          topic="bug-fix", tags=["ops", "concurrency"])

    # Check usage stats
    stats()

Requirements:
    pip install requests

Configuration:
    Set environment variables:
    - SMEM_URL: Service URL (default: http://localhost:8765)
    - STARSHIP_HOME: Base directory (default: ~/.starship)
    - CREW_NAME: Your crew member name (default: unknown)
"""

import json
import os
import time
import requests
from datetime import datetime
from pathlib import Path
from typing import Optional

# ── Configuration ────────────────────────────────────────────────────────────

SERVICE_URL = os.environ.get("SMEM_URL", "http://localhost:8765")
STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
USAGE_LOG = STARSHIP_HOME / "logs" / "smem_usage.jsonl"
USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)

# Caller identity — set CREW_NAME env var
_CALLER = os.environ.get("CREW_NAME", "unknown")

# Session ID — unique per process, groups calls within one session
_SESSION_ID = f"{_CALLER}_{int(time.time())}"


def _get_collection_count(collection: str) -> Optional[int]:
    """Get current document count for a collection."""
    try:
        r = requests.get(f"{SERVICE_URL}/collections", timeout=3)
        if r.status_code == 200:
            for col in r.json().get("collections", []):
                if col["name"] == collection:
                    return col["count"]
    except Exception:
        pass
    return None


def _log_usage(action: str, collection: str, latency_ms: float, **extra):
    """Append usage entry to the smem usage log."""
    entry = {
        "ts": datetime.now().isoformat(),
        "action": action,
        "collection": collection,
        "latency_ms": round(latency_ms, 1),
        "caller": _CALLER,
        "session": _SESSION_ID,
        "collection_size": _get_collection_count(collection),
        **extra,
    }
    with open(USAGE_LOG, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def query(question: str, collection: str = "memory_ship", top_k: int = 5) -> list[dict]:
    """Query semantic memory. Returns list of result dicts with content, metadata, distance."""
    t0 = time.time()
    try:
        r = requests.post(
            f"{SERVICE_URL}/query",
            json={"query": question, "collection": collection, "top_k": top_k},
            timeout=10,
        )
        latency = (time.time() - t0) * 1000
        r.raise_for_status()
        results = r.json().get("results", [])
        _log_usage("query", collection, latency,
                   question=question[:200], result_count=len(results),
                   top_distance=results[0]["distance"] if results else None)
        return results
    except requests.exceptions.ConnectionError:
        _log_usage("query", collection, 0, error="connection_refused", question=question[:200])
        print("[smem] Service not reachable at", SERVICE_URL)
        return []
    except Exception as e:
        latency = (time.time() - t0) * 1000
        _log_usage("query", collection, latency, error=str(e), question=question[:200])
        print(f"[smem] Query failed: {e}")
        return []


def write(content: str, collection: str = None,
          topic: str = "general", tags: Optional[list[str]] = None,
          metadata: Optional[dict] = None) -> Optional[str]:
    """Write to semantic memory. Returns document ID on success, None on failure.

    Default collection is memory_{CREW_NAME} (personal memory).
    """
    if collection is None:
        collection = f"memory_{_CALLER}"

    meta = {"type": "lesson", "topic": topic}
    if tags:
        meta["tags"] = tags
    if metadata:
        meta.update(metadata)

    t0 = time.time()
    try:
        r = requests.post(
            f"{SERVICE_URL}/ingest",
            json={"content": content, "collection": collection, "metadata": meta},
            timeout=10,
        )
        latency = (time.time() - t0) * 1000
        r.raise_for_status()
        doc_id = r.json().get("document_id")
        _log_usage("write", collection, latency,
                   content_len=len(content), topic=topic, doc_id=doc_id)
        return doc_id
    except requests.exceptions.ConnectionError:
        _log_usage("write", collection, 0, error="connection_refused", content_len=len(content))
        print("[smem] Service not reachable at", SERVICE_URL)
        return None
    except Exception as e:
        latency = (time.time() - t0) * 1000
        _log_usage("write", collection, latency, error=str(e), content_len=len(content))
        print(f"[smem] Write failed: {e}")
        return None


def query_all(question: str, collections: Optional[list[str]] = None,
              top_k: int = 5) -> list[dict]:
    """Query across multiple collections, merge results by distance.

    Defaults to memory_ship + memory_{caller}. Results include a 'collection'
    field so you know where each result came from.
    """
    if collections is None:
        collections = ["memory_ship"]
        if _CALLER != "unknown":
            collections.append(f"memory_{_CALLER}")

    all_results = []
    t0 = time.time()
    for col in collections:
        try:
            r = requests.post(
                f"{SERVICE_URL}/query",
                json={"query": question, "collection": col, "top_k": top_k},
                timeout=10,
            )
            r.raise_for_status()
            for result in r.json().get("results", []):
                result["collection"] = col
                all_results.append(result)
        except Exception:
            pass

    latency = (time.time() - t0) * 1000

    all_results.sort(key=lambda x: x.get("distance", 999))
    merged = all_results[:top_k]

    _log_usage("query_all", ",".join(collections), latency,
               question=question[:200], result_count=len(merged),
               collections_searched=len(collections),
               top_distance=merged[0]["distance"] if merged else None)

    return merged


def stats(days: int = 7):
    """Print usage stats from the log."""
    if not USAGE_LOG.exists():
        print("[smem] No usage log yet.")
        return

    entries = []
    for line in USAGE_LOG.read_text().strip().split("\n"):
        if line:
            entries.append(json.loads(line))

    if not entries:
        print("[smem] No usage entries.")
        return

    cutoff = datetime.now().timestamp() - (days * 86400)
    recent = [e for e in entries if datetime.fromisoformat(e["ts"]).timestamp() > cutoff]

    queries = [e for e in recent if e["action"] == "query"]
    writes = [e for e in recent if e["action"] == "write"]
    errors = [e for e in recent if "error" in e]

    avg_q_latency = sum(e["latency_ms"] for e in queries) / len(queries) if queries else 0
    avg_w_latency = sum(e["latency_ms"] for e in writes) / len(writes) if writes else 0

    print(f"[smem] Usage stats (last {days} days):")
    print(f"  Queries:  {len(queries)}  (avg {avg_q_latency:.0f}ms)")
    print(f"  Writes:   {len(writes)}  (avg {avg_w_latency:.0f}ms)")
    print(f"  Errors:   {len(errors)}")
    print(f"  Total:    {len(recent)} calls")

    collections = {}
    for e in recent:
        c = e.get("collection", "unknown")
        collections[c] = collections.get(c, 0) + 1
    print(f"  By collection: {collections}")
