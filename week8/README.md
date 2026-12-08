# Week 8: Give your intent a schema

| Part | Files |
|---|---|
| G1: Model | `wic2005-intent.yang`, `intent.yaml` |
| G2: Gate | `validate.py`, `sync.py` |
| G3: Tests | `tests/`, `run_tests.sh`, `evidence/tests.txt`, `evidence/gate.txt` |
| G4: Model change | `old/wic2005-intent.yang`, `scratch/wic2005-intent.yang`, `evidence/update.txt` |
| G5: Answers | this README |

---

## 1) Which rules could you not express in YANG, or only awkwardly? Where should they live instead, and why there?

*(Try 10.NN.40.5/24 — a prefix with host bits set — against your model, and against the lab API.)*

**Test 10.99.40.5/24**

```
root@5c52ff2553ae:/lab# sed 's#src: 10.99.40.0/24#src: 10.99.40.5/24#' intent.yaml > /tmp/hostbits.yaml
root@5c52ff2553ae:/lab# grep 10.99.40.5 /tmp/hostbits.yaml
  - {action: permit, src: 10.99.40.5/24, dst: 10.99.20.0/24, protocol: udp, port: 5060, description: voip-to-sip-server}
root@5c52ff2553ae:/lab# python3 validate.py /tmp/hostbits.yaml
VALID: /tmp/hostbits.yaml matches wic2005-intent.yang
root@5c52ff2553ae:/lab# TOKEN=$(curl -s -X POST http://api:8000/api/v1/auth/token \
>   -H 'Content-Type: application/json' \
>   -d "{\"username\":\"$LAB_USERNAME\",\"password\":\"$LAB_PASSWORD\"}" | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')
root@5c52ff2553ae:/lab#
root@5c52ff2553ae:/lab# curl -s -X POST http://api:8000/api/v1/acl/entries \
>   -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
>   -d '{"action":"permit","src":"10.99.40.5/24","dst":"10.99.20.0/24","protocol":"udp","port":5060,"description":"hostbits-test"}' \
>   -w '\nHTTP %{http_code}\n'
{
  "error": "src must be a network in CIDR form, such as 10.0.10.0/24"
}

HTTP 422
```

This proves that the yang file/model accepted it because it only checks the format but the API container rejected it with error 422 because there is actual code that checks the network maths. YANG only has text patterns. Thus, these checks should live in the server side (in this case the API container) with real code that does the checking.

---

## 2) Your address rule is about your own block. How would one model, shared by the whole class, express "addresses from the owner's block"?

The yang file would have to look like this because every student has a different block

```yang
leaf owner-nn {
  type uint8;
  mandatory true;
}
...
leaf src {
  type inet:ipv4-prefix;
  must "starts-with(., concat('10.', /owner-nn, '.'))" {
    error-message "Address must be inside the owner's block.";
  }
}
leaf dst {
  type inet:ipv4-prefix;
  must "starts-with(., concat('10.', /owner-nn, '.'))" {
    error-message "dst must be inside the owner's block.";
  }
}
```

A pattern is fixed text and can't change per student, but a `must` can read a value from the data (owner-nn), so one model can check everyone's block correctly.

---

## 3) In Week 7's lab API, which data would be config false if it had a YANG model? Name three things.

- ACL entry id
- Audit log
- Devices

All are ro

---

## 4) Week 7's API answered a bad VLAN with a 422. If the API validated against your model, what would that answer tell the client that it can't now?

A 422 only says "this request is bad". A YANG rejection says what is wrong, exactly where, for every mistake, and the client can find out without contacting the server.

---

## 5) Which change in G4 would break your sync.py, or someone else's client — and why didn't yours?

Removing the student_id_last4 leaf will break sync.py because validate() will return INVALID because my intent still contains `student_id_last4: "2299"`. The new model without the leaf no longer knows that field so it rejects the whole intent. Every other user's intent that has that field breaks as well.

Adding the optional log leaf does not break because my intent has no log field and log is defined as optional in the YANG file. If its missing, then itll just default to false. sync.py's validate() will still say VALID.

---

## 6) Your network later gains a measured value for each entry, such as the round-trip time to a server. Is it configuration or state? How is that marked in YANG, and which NMDA datastore would you read it from?

State because its measured by the network. Its marked with config false.

**Which NMDA datastore?**

From `<operational>` which holds config plus live state. `<running>` and `<intended>` only hold configuration.

---

## AI use

Claude
- Explained the lab steps, YANG concepts and the output of each command
- Helped write and test wic2005-intent.yang, to_json() in validate.py, the gate in sync.py and the test files
- Helped me check my G5 answers
