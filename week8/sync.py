#!/usr/bin/env python3
"""Make the lab API match intent.yaml.

    python3 sync.py intent.yaml --dry-run   # print the plan, change nothing
    python3 sync.py intent.yaml             # plan, apply, then check
"""
import json
import os
import random
import sys
import time
import uuid

import requests
import yaml

from validate import validate  # the gate: rules live in wic2005-intent.yang

API = os.environ.get("LAB_API_URL", "http://api:8000")

class Client:
    def __init__(self):
        self.token = None
        self.requests = 0

    def login(self):
        try:
            user, password = os.environ["LAB_USERNAME"], os.environ["LAB_PASSWORD"]
        except KeyError:
            sys.exit("Set LAB_USERNAME and LAB_PASSWORD in the environment first.")
        r = requests.post(f"{API}/api/v1/auth/token", json={"username": user, "password": password}, timeout=5)
        r.raise_for_status()
        self.token = r.json()["token"]
        print(f"  (logged in as {user})")

    def call(self, method, path, body=None, key=None, gone_ok=False):
        """Send one request, retrying until it succeeds. Only use it for requests that are
        safe to repeat: GET, PUT, DELETE, or a POST carrying an Idempotency-Key."""
        if self.token is None:
            self.login()
        data = None if body is None else json.dumps(body)  # same bytes on every retry
        failures = 0
        while True:
            headers = {"Authorization": f"Bearer {self.token}"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            if key:
                headers["Idempotency-Key"] = key
            self.requests += 1
            try:
                r = requests.request(method, f"{API}{path}", data=data, headers=headers, timeout=5)
            except (requests.ConnectionError, requests.Timeout):
                r, problem = None, "no response"
            else:
                problem = "503" if r.status_code == 503 else None

            if r is not None and r.status_code == 401:      # token expired
                print("  401: token expired, logging in again")
                self.login()
                continue
            if r is not None and r.status_code == 429:      # too fast
                time.sleep(int(r.headers.get("Retry-After", "1")))
                continue
            if problem:                                      # 503 or lost reply: back off
                failures += 1
                if failures >= 6:
                    sys.exit(f"giving up on {method} {path} after {failures} tries ({problem})")
                wait = 2 ** (failures - 1) + random.uniform(0, 0.5)
                print(f"  {method} {path}: {problem}, retrying in {wait:.1f}s")
                time.sleep(wait)
                continue
            if gone_ok and r.status_code == 404:  # DELETE whose first reply was lost: already gone
                return None
            r.raise_for_status()
            return r

def acl_key(e):
    """What makes two ACL entries 'the same rule' (the server's id doesn't count)."""
    return (e["action"], e["src"], e["dst"], e.get("protocol", "any"), e.get("port"), e.get("description", ""))


def read_state(c):
    vlans = {v["id"]: v["name"] for v in c.call("GET", "/api/v1/vlans").json()["items"]}
    acl = c.call("GET", "/api/v1/acl/entries").json()["items"]
    return vlans, acl

def make_plan(intent, vlans, acl):
    plan = []
    want_vlans = {v["id"]: v["name"] for v in intent["vlans"]}
    for vid, name in sorted(want_vlans.items()):
        if vid not in vlans:
            plan.append(("create VLAN", vid, name))
        elif vlans[vid] != name:
            plan.append(("rename VLAN", vid, name))
    for vid in sorted(vlans):
        if vid != 1 and vid not in want_vlans:
            plan.append(("delete VLAN", vid, vlans[vid]))

    want_acl = [acl_key(e) for e in intent["acl"]]
    unmatched = list(want_acl)
    for e in acl:  # keep one server entry per wanted rule; anything else goes
        k = acl_key(e)
        if k in unmatched:
            unmatched.remove(k)
        else:
            plan.append(("delete ACL", e["id"], k))
    for k in unmatched:
        plan.append(("add ACL", None, k))
    return plan


def show(plan):
    if not plan:
        print("Plan: nothing to do, the API already matches the intent.")
    for action, ident, what in plan:
        print(f"  {action:12} {'' if ident is None else ident}  {what}")

def apply(c, plan):
    for action, ident, what in plan:
        if action in ("create VLAN", "rename VLAN"):
            c.call("PUT", f"/api/v1/vlans/{ident}", {"id": ident, "name": what})  # PUT: idempotent
        elif action == "delete VLAN":
            c.call("DELETE", f"/api/v1/vlans/{ident}", gone_ok=True)  # DELETE: idempotent
        elif action == "delete ACL":
            c.call("DELETE", f"/api/v1/acl/entries/{ident}", gone_ok=True)
        elif action == "add ACL":
            fields = ("action", "src", "dst", "protocol", "port", "description")
            body = {f: v for f, v in zip(fields, what) if v is not None}
            key = str(uuid.uuid4())  # one key per entry, chosen BEFORE the first attempt
            c.call("POST", "/api/v1/acl/entries", body, key=key)
        print(f"  done: {action} {'' if ident is None else ident}")

def main():
    if len(sys.argv) < 2:
        sys.exit("usage: python3 sync.py intent.yaml [--dry-run]")

    ok, msg = validate(sys.argv[1])          # check against the model before anything else
    if not ok:
        print(f"INVALID: {sys.argv[1]}, no plan, no request sent")
        print(msg)
        sys.exit(1)

    with open(sys.argv[1]) as f:
        intent = yaml.safe_load(f)
    dry_run = "--dry-run" in sys.argv

    c = Client()
    vlans, acl = read_state(c)
    plan = make_plan(intent, vlans, acl)
    print(f"Plan ({len(plan)} changes):")
    show(plan)
    if dry_run or not plan:
        return

    apply(c, plan)
    vlans, acl = read_state(c)
    left = make_plan(intent, vlans, acl)       # re-plan: should be empty now
    if left:
        print("MISMATCH: the API still differs from the intent:")
        show(left)
        sys.exit(1)
    print(f"OK: the API matches the intent ({len(vlans)} VLANs, {len(acl)} ACL entries, {c.requests} requests).")


if __name__ == "__main__":
    main()