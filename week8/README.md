# Week 8: Give your intent a schema

| Part | Files |
|---|---|
| G1: Model | `wic2005-intent.yang`, `intent.yaml` |
| G2: Gate | `validate.py`, `sync.py` |
| G3: Tests | `tests/`, `run_tests.sh`, `evidence/tests.txt`, `evidence/gate.txt` |
| G4: Model change | `old/wic2005-intent.yang`, `scratch/wic2005-intent.yang`, `evidence/update.txt` |
| G5: Answers | this README |

---

## 1. Which rules could you not express in YANG, or only awkwardly? Where should they live instead, and why there?

*(Try 10.NN.40.5/24, a prefix with host bits set, against your model and against the lab API.)*

**Test: `10.99.40.5/24`**

Against my model:

```bash
sed 's#src: 10.99.40.0/24#src: 10.99.40.5/24#' intent.yaml > /tmp/hostbits.yaml
python3 validate.py /tmp/hostbits.yaml
```
```
VALID: /tmp/hostbits.yaml matches wic2005-intent.yang
```

Against the Week 7 lab API:

```bash
TOKEN=$(curl -s -X POST http://api:8000/api/v1/auth/token \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"$LAB_USERNAME\",\"password\":\"$LAB_PASSWORD\"}" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')

curl -s -X POST http://api:8000/api/v1/acl/entries \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"action":"permit","src":"10.99.40.5/24","dst":"10.99.20.0/24","protocol":"udp","port":5060,"description":"hostbits-test"}' \
  -w '\nHTTP %{http_code}\n'
```
```
{
  "error": "src must be a network in CIDR form, such as 10.0.10.0/24"
}
HTTP 422
```

| | `10.99.40.5/24` |
|---|---|
| My YANG model | accepted |
| Week 7 API | rejected (422) |

- The YANG model accepted it because it only checks the **format**.
- The API rejected it because it has real code that does the **network maths** (host bits must be zero).
- YANG only has text patterns, so it can't do this kind of check neatly.
- **Where it should live:** on the server side (here, the API container), with real code that does the checking.

---

## 2. Your address rule is about your own block. How would one model, shared by the whole class, express "addresses from the owner's block"?

Every student has a different block, so the block can't be written into a fixed pattern. Instead, the owner's number goes in the data, and a `must` checks each address against it:

```yang
leaf owner-nn {
  type uint8;
  mandatory true;
}
...
leaf src {
  type inet:ipv4-prefix;
  must "starts-with(., concat('10.', /owner-nn, '.'))" {
    error-message "src must be inside the owner's block.";
  }
}
leaf dst {
  type inet:ipv4-prefix;
  must "starts-with(., concat('10.', /owner-nn, '.'))" {
    error-message "dst must be inside the owner's block.";
  }
}
```

A pattern is fixed text and can't change per student, but a `must` can read a value from the data (`owner-nn`), so one model can check everyone's block correctly.

---

## 3. In Week 7's lab API, which data would be `config false` if it had a YANG model? Name three things.

- **ACL entry `id`**: assigned by the server
- **Audit log**: a record of what happened
- **Devices**: read-only inventory

All three are read-only (`ro`): the API reports them, and you can't configure them.

---

## 4. Week 7's API answered a bad VLAN with a 422. If the API validated against your model, what would that answer tell the client that it can't now?

A 422 only says "this request is bad". A YANG rejection says:

- **what** is wrong (which rule failed, with its error message),
- **exactly where** (the path to the bad node),
- **every mistake** at once,
- and the client can find out **without contacting the server**, using the same model.

---

## 5. Which change in G4 would break your `sync.py`, or someone else's client, and why didn't yours?

**Breaks: removing the `student_id_last4` leaf (scratch copy)**
- My intent still contains `student_id_last4: "2299"`.
- The new model no longer knows that field, so it rejects the whole intent.
- `validate()` returns INVALID, so `sync.py` refuses to run.
- Every other user's intent that has that field breaks as well.

**Doesn't break: adding the optional `log` leaf (my revision 2)**
- My intent has no `log` field, and `log` is optional in the YANG file.
- If it's missing, it just defaults to `false`.
- `sync.py`'s `validate()` still says VALID.

---

## 6. Your network later gains a measured value for each entry, such as the round-trip time to a server. Is it configuration or state? How is that marked in YANG, and which NMDA datastore would you read it from?

- **State**, because it's measured by the network.
- Marked with **`config false`** in YANG.
- Read from **`<operational>`**, which holds config plus live state. `<running>` and `<intended>` only hold configuration.

---

## AI use

**Claude**
- Explained the lab steps, YANG concepts and the output of each command
- Helped write and test `wic2005-intent.yang`, `to_json()` in `validate.py`, the gate in `sync.py` and the test files
- Helped me check my G5 answers
