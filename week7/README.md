## AI USE
Tools Used and purpose
CLAUDE 
- Help write and understand code
- Guide me into understanding the output of each evidence
- Help answer Q3 and Q4 in E4


### How does sync.py decide what to change? Walk through one VLAN that was created, one that was renamed or deleted, and one ACL entry.
It reads the `intent.yaml` file and gets the state of the configuration from `read_state()` whereelse `make_plan()` compares and produces a list of changes.

VLAN that was created: VLAN 30 (Guests) - seq:2 in `apply.txt`
The plan gets created because the VLAN is in intent.yaml but not in the API container so the VLAN gets created.

VLAN that was renamed: VLAN 10 - seq:1 in `apply.txt`
The API container config has `10: users` and intent.yaml has `10: staff` and since the VLAN is the same but the name is different, the plan gets 'rename'

VLAN that was deleted: VLAN 99 - seq:7 in `apply.txt`
The API container has `99: old-guest` but not in intent.yaml, thus the plan gets 'delete VLAN 99' via DELETE /api/v1/vlans/99

ACL entry: guests-no-ssh - seq:8 in `apply.txt`
The fresh API container has no entries so it adds the ACL via POST /api/v1/acl/entries plus an Idempotency-Key

### For each kind of request your script sends, why is it safe to retry — or why doesn't your script retry it?
The retry is only safe because the sending of a request of the same thing leaves the same result gives back the same result as the first send or in other words idempotent. The script does not retry because for error codes `400, 403, 404 (except DELETE), 409, 422`, these makes it so the request itself is wrong. `raise_for_status()` stops the script with a error message as an exception and if there are consequetive 6 failures, the script stops rather than keep retrying.

GET /vlans, /acl/entries - safe to retry because reading changes nothing.
PUT /vlans/{id} - safe to retry because afer a VLAN is changed, the second retry wont change anything since it matches
DELETE /vlans/{id}, /acl/entries/{id} - Safe to retry because entries deleted stay deleted. A retry gets error 404
POST /acl/entries - POAR ia not idempotent but since we have an Idempotency key, a retry with the same key avoids the same result from being applied


As seen in `apply.txt`, there is more than 12 write attempts because of retrie but the audit only has 12 entries so the retry is safe.

### VLANs have PUT; ACL entries only have POST. How did that change your design, and how do you choose each Idempotency-Key? What would go wrong with a new key for every attempt — or the same key for every run?
For the VLAN, PUT is idempotent so retires is safe and no key is needed but a every ACL POST must carry an Idempotency key because POST isnt idempotent.
The key is made once per entry before the first attempt and reused on every retry of that entry.
If a new key for every attempt, the server sees each entry as a new reuqest and adds the ACL rule again creating dups. 
If a same key is used every run, a later run that needs to re-add a rule gets the old answer replayed and nothing added, so the rule stays missing. Reusing one key with a different body also gets 422.

Conclusion, same key is only for retries of one chnage and if there is a new change, then a new key is needed.

In `apply.txt`, the 5th ACL POST got a error 503 and was retried with the same key and the audit shows ACL entries 1-5 added once each.

### What happens if two people run sync.py with different intents at the same moment? What would the API need to make that safe?
The write attempts will mix together. For example, if someone has an intent that adds a VLAN but the other doesnt have it, if the other applies the change last, then the script deletes it.

To make it safe, add versioning so the script rereads and replans instead of overwriting blindly. Keeping only a single intent file as a single source of truth would be ideal as well.

### Where are your credentials, and how did you make sure no token or password is in your repository?
My credentials are only stored as env variables inside the client container by using `export LAB_USERNAME=netops LAB_PASSWORD=netops-pass` 
No token is ever saved because it lives only in memory `self.token` and is sent in the `Authorization` header. Its gone after the script ends and is never printed and saved to any file. Proper practice is to use a .env file and add it to `.gitignore` so it doesnt get pushed to github repo.