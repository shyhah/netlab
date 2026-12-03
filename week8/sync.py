#!/usr/bin/env python3
"""sync.py: make the lab API match intent.yaml (Week 8: the intent is checked against a YANG model first).

Usage:
    python3 sync.py intent.yaml --dry-run   # print the plan, change nothing
    python3 sync.py intent.yaml             # plan, apply, then check

Settings come from the environment, never from this file:
    LAB_API_URL   (default http://api:8000)
    LAB_USERNAME
    LAB_PASSWORD

How it works:
  0. check  - validate.py checks the intent against wic2005-intent.yang. If it breaks
              the model, sync.py prints why and stops: no plan, no request to the API
  1. read   - GET the VLANs and ACL entries that are on the API now
  2. plan   - compare them with intent.yaml: what to create, change and delete
  3. apply  - VLANs with PUT and DELETE (idempotent), new ACL entries with
              POST plus an Idempotency-Key, unwanted ACL entries with DELETE
  4. check  - read everything back and plan again: an empty plan means it matches
"""
import argparse
import json
import os
import random
import sys
import time
import uuid

import requests
import yaml

from validate import validate

API = os.environ.get("LAB_API_URL", "http://api:8000").rstrip("/")
MAX_FAILURES = 15  # 503s or lost responses in a row for one request before sync.py gives up


class Client:
    """Talks to the API. Handles login, 401 (expired token), 429, 503 and lost responses."""

    def __init__(self):
        self.user = os.environ.get("LAB_USERNAME")
        self.password = os.environ.get("LAB_PASSWORD")
        if not self.user or not self.password:
            sys.exit("set LAB_USERNAME and LAB_PASSWORD in the environment first")
        self.token = None
        self.writes = 0  # write requests sent (including retries)

    def login(self):
        r = requests.post(f"{API}/api/v1/auth/token",
                          json={"username": self.user, "password": self.password}, timeout=5)
        r.raise_for_status()
        self.token = r.json()["token"]

    def call(self, method, path, body=None, key=None, ok_404=False):
        """Send one request, retrying only when it is safe.

        GET, PUT and DELETE are idempotent, so they can be repeated.
        POST is only repeated with the SAME Idempotency-Key, so the API
        replays the first result instead of adding a second entry.
        """
        if self.token is None:
            self.login()
        # Encode the body once, so every retry sends exactly the same bytes
        # (the API compares the bytes when it sees an Idempotency-Key again).
        data = None if body is None else json.dumps(body, sort_keys=True)
        failures = 0
        while True:
            headers = {"Authorization": f"Bearer {self.token}"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            if key:
                headers["Idempotency-Key"] = key
            if method != "GET":
                self.writes += 1
            try:
                r = requests.request(method, API + path, data=data, headers=headers, timeout=5)
            except (requests.ConnectionError, requests.Timeout) as e:
                r, problem = None, f"no response ({type(e).__name__})"
            else:
                problem = None

            if r is not None and r.ok:
                return r
            if r is not None and r.status_code == 404 and ok_404:
                return r  # a DELETE whose earlier try already worked
            if r is not None and r.status_code == 401:
                print("    401: token expired - logging in again")
                self.login()
                continue  # the API rejected it before doing anything, so it is safe to resend
            if r is not None and r.status_code == 429:
                wait = float(r.headers.get("Retry-After", "1"))
                print(f"    429: rate limited - waiting {wait:g}s")
                time.sleep(wait)
                continue
            if r is None or r.status_code == 503:
                failures += 1
                if failures >= MAX_FAILURES:
                    sys.exit(f"giving up on {method} {path} after {failures} failed tries")
                wait = min(2 ** (failures - 1), 8) * 0.5 + random.uniform(0, 0.5)
                print(f"    {problem or '503: unavailable'} - retry {failures} in {wait:.1f}s")
                time.sleep(wait)
                continue
            sys.exit(f"{method} {path} failed: {r.status_code} {r.text}")

    def get_all(self, path):
        """GET every page of a collection (follows 'next')."""
        items, url = [], path
        while url:
            body = self.call("GET", url).json()
            items.extend(body["items"])
            nxt = body.get("next")
            url = nxt[nxt.index("/api/"):] if nxt else None
        return items


# ---------- reading and comparing ----------

ACL_FIELDS = ("action", "src", "dst", "protocol", "port", "description")


def acl_key(e):
    """The parts of an ACL entry that matter, filled in with the API's defaults."""
    return (e["action"], e["src"], e["dst"], e.get("protocol") or "any",
            e.get("port"), e.get("description") or "")


def acl_text(e):
    port = "" if e.get("port") is None else f"/{e['port']}"
    return (f"{e['action']} {e['src']} -> {e['dst']} {e.get('protocol') or 'any'}{port}"
            f" ({e.get('description') or ''})")


def load_intent(path):
    """Read an intent that validate() has already accepted. The model checks every rule."""
    with open(path) as f:
        intent = yaml.safe_load(f)
    vlans = {v["id"]: v["name"] for v in intent["vlans"]}
    acl = [{k: e[k] for k in ACL_FIELDS if k in e} for e in intent["acl"]]
    return vlans, acl


def read_state(client):
    vlans = {v["id"]: v["name"] for v in client.get_all("/api/v1/vlans")}
    acl = client.get_all("/api/v1/acl/entries")
    return vlans, acl


def make_plan(want_vlans, want_acl, have_vlans, have_acl):
    """Return a list of steps. Each step is (kind, text, details)."""
    plan = []
    # VLANs: create or rename what's in the file, delete what isn't (never VLAN 1).
    for vid, name in sorted(want_vlans.items()):
        if vid not in have_vlans:
            plan.append(("vlan-put", f"create VLAN {vid} {name}", (vid, name)))
        elif have_vlans[vid] != name:
            plan.append(("vlan-put", f"rename VLAN {vid} {have_vlans[vid]} -> {name}", (vid, name)))
    for vid in sorted(have_vlans):
        if vid not in want_vlans and vid != 1:
            plan.append(("vlan-delete", f"delete VLAN {vid} {have_vlans[vid]}", vid))

    # ACL entries: there is no PUT, so an entry is either kept, added or deleted.
    # Each wanted entry is matched with one entry on the API; the rest are extras.
    unmatched = list(have_acl)
    for e in want_acl:
        match = next((h for h in unmatched if acl_key(h) == acl_key(e)), None)
        if match:
            unmatched.remove(match)
        else:
            plan.append(("acl-post", f"add ACL entry: {acl_text(e)}", e))
    for h in unmatched:
        plan.append(("acl-delete", f"delete ACL entry {h['id']}: {acl_text(h)}", h["id"]))
    return plan


# ---------- applying ----------

def apply(client, plan):
    # Choose every Idempotency-Key now, once, before the first attempt.
    # A retry of the same POST reuses its key; the next run gets new keys.
    keys = {id(step): str(uuid.uuid4()) for step in plan if step[0] == "acl-post"}
    for step in plan:
        kind, text, detail = step
        print(f"  {text}")
        if kind == "vlan-put":
            vid, name = detail
            client.call("PUT", f"/api/v1/vlans/{vid}", {"name": name})
        elif kind == "vlan-delete":
            client.call("DELETE", f"/api/v1/vlans/{detail}", ok_404=True)
        elif kind == "acl-post":
            r = client.call("POST", "/api/v1/acl/entries", detail, key=keys[id(step)])
            replay = " (replayed)" if r.headers.get("Idempotent-Replayed") else ""
            print(f"    -> entry {r.json()['id']}{replay}")
        elif kind == "acl-delete":
            client.call("DELETE", f"/api/v1/acl/entries/{detail}", ok_404=True)


def main():
    p = argparse.ArgumentParser(description="Make the lab API match intent.yaml")
    p.add_argument("intent", help="the intent file, e.g. intent.yaml")
    p.add_argument("--dry-run", action="store_true", help="print the plan and change nothing")
    args = p.parse_args()

    # The gate: check the intent against the YANG model before anything else,
    # even before looking for credentials. An invalid intent never reaches the API.
    ok, message = validate(args.intent)
    if not ok:
        print(f"INVALID: {args.intent} breaks wic2005-intent.yang - nothing was planned or sent.")
        print(message)
        sys.exit(1)
    print(f"VALID: {args.intent} matches wic2005-intent.yang")

    want_vlans, want_acl = load_intent(args.intent)
    client = Client()

    print(f"Reading {API} ...")
    have_vlans, have_acl = read_state(client)
    print(f"  {len(have_vlans)} VLANs and {len(have_acl)} ACL entries on the API now")

    plan = make_plan(want_vlans, want_acl, have_vlans, have_acl)
    print(f"Plan: {len(plan)} change(s)")
    for _, text, _ in plan:
        print(f"  {text}")
    if not plan:
        print("  nothing to do: the API already matches the intent")

    if args.dry_run:
        print("Dry run: nothing was changed.")
        return
    if plan:
        print("Applying ...")
        apply(client, plan)

    print("Checking ...")
    have_vlans, have_acl = read_state(client)
    left = make_plan(want_vlans, want_acl, have_vlans, have_acl)
    if left:
        print(f"MISMATCH: {len(left)} difference(s) still left:")
        for _, text, _ in left:
            print(f"  {text}")
        sys.exit(1)
    print(f"MATCH: the API holds {len(have_vlans)} VLANs and {len(have_acl)} ACL entries, as intended.")
    print(f"Write requests sent: {client.writes}")


if __name__ == "__main__":
    main()
