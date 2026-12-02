# Week 7 lab: API fundamentals

## 1. What does `docker network inspect apilab` show, and how is it built from Week 6's building blocks?

It shows a bridge network named `apilab` with subnet 172.18.0.0/16 and gateway 172.18.0.1. Two containers are connected to it which are `api` at 172.18.0.2 and `client` at 172.18.0.3, each with its own MAC address. It is built from the same building blocks as Week 6 : each container has its own network namespace, connected through a veth pair to a Linux bridge (`"Driver": "bridge"`). Docker also provides DNS, so the client can reach the API using its container name `api`.

## 2. For each status code in Step 2, what should a client do next, and which should it never retry?

- 404 Not Found: check the URL or resource ID. Never retry the same request.
- 405 Method Not Allowed: Use the HTTP method supported by the endpoint. Never retry with the same method.
- 400 Bad Request: fix the request body (broken JSON). Never retry without making corrections.
- 422 Unprocessable Entity: fix the invalid value such as using a VLAN ID within the allowed range because VLAN 5000 is out of range. Never retry with the same value.
- 409 Conflict: Check the existing VLAN and update it if necessary instead of repeating the same POST request.
- 403 Forbidden: use an account that has permission. Never retry with the same account.
- 429 Too Many Requests: wait the seconds in `Retry-After`, then retry.

The 4xx codes except 429 mean the request itself is wrong, so sending it again gives the same error.

## 3. Why did `retry_naive.py` create duplicates, how does the fix prevent them, and why must the key be chosen once?

With the chaos on, the server created the ACL entry but dropped the reply. `retry_naive.py` assumed the POST request had failed and sent another POST request, creating a duplicate entry. For example, entry 8 was created but its reply was lost. The retry then created entry 9. This happened because POST is not idempotent.

`retry_safe.py` fixes this by sending an `Idempotency-Key` with every attempt. If the server receives the same key and request body again, it replays the first result instead of creating another entry. With the chaos still on, three runs gave exactly three writes (`audit-step4.txt`).

The key must be chosen once before the first attempt and reused for every retry. If a new key is generated for each attempt, the server treats each request as a new operation, which can create duplicates again.

## 4. How many requests did `inventory.py` send, and why more than the number of pages?

240 devices with 10 devices per page, so 24 pages were needed. In Step 5, `inventory.py` sent 30 requests (24 page requests + 6 retries: 3 after 429 and 3 after 503). In Step 6, it sent 37 requests (24 page requests + 11 retries after 429 and 2 after 401, when it logged in again). Both steps successfully retrieved all 240 devices, matching the `X-Total-Count` header.

## 5. What did you find in the OpenAPI document that you'd never have guessed?

The devices endpoint has a `site` filter (kl-hq, pj-dc, penang or johor), which the lecture never mentioned. For example, using `?site=penang` returned only switches from Penang. The document also says the maximum `limit` is 50, that a single ACL entry only allows GET and DELETE (no PUT), and reusing an `Idempotency-Key` with a different request body results in a 422 error.


# Week 7 assignment: make the API match your intent

## 1. How does sync.py decide what to change?

sync.py reads the VLANs and ACL entries from the API, compares them with intent.yaml, and creates a plan to make the API match the intended configuration.

- Created : VLAN 30 is in intent.yaml but not on the API, so sync.py sends PUT /api/v1/vlans/30 to create it with the name VLAN30.
- Renamed : VLAN 20 exists on the API as servers, but intent.yaml specifies VLAN20, so sync.py sends PUT to update its name.
- Deleted : VLAN 99 exists on the API but not in intent.yaml, so sync.py sends DELETE /api/v1/vlans/99. VLAN 1 is never deleted.
- ACL entry : sync.py compares all six fields (action, src, dst, protocol, port, description) using the API's defaults when a field is missing. "deny 10.40.30.0/24 -> 10.40.20.0/24 any" was not on the API, so sync.py added it using POST. An entry on the API that is not in intent.yaml is deleted. Since ACL entries do not support PUT, changing one means deleting the old entry and adding a new one.

## 2. For each kind of request your script sends, why is it safe to retry — or why doesn't your script retry it?

- GET : Only reads data, so repeating it does not change anything.
- PUT : Sets the VLAN to the specified values. Sending the same request again produces the same final state.
- DELETE : Removes the item. If the first try worked but the reply was lost, the retry returns 404, which sync.py treats as already deleted.
- POST : Is not idempotent, so sync.py uses an Idempotency-Key. When retrying, it sends the same key and the same body, and the API replays the first answer instead of adding a second entry (a duplicate). In apply.txt, entries 1, 2, 3 and 5 were replayed, and the audit shows only 12 writes.
- 401, 429 and 503 : In this lab, these responses are returned before the API makes any changes, so the request can be sent again after logging in or waiting.

## 3. VLANs have PUT; ACL entries only have POST. How did that change your design, and how do you choose each Idempotency-Key? What would go wrong with a new key for every attempt — or the same key for every run?

A VLAN's id is chosen by the client, so sync.py can use PUT /api/v1/vlans/30 to create or update it. Repeating the request produces the same result. An ACL entry's id is chosen by the server, and POST is used to create it. Repeating POST could create duplicate entries.

sync.py generates a new random key (uuid4) for each ACL entry before its first attempt. Then, it reuses that key for every retry of that entry.

- A new key for every retry : would be incorrect because the API would treat each retry as a new request and could create duplicates.
- The same key on every run : would also be incorrect because the API might replay an old response instead of creating the entry again if it had been deleted. If the request body changes, the API rejects the reused key with 422.

## 4. What happens if two people run sync.py with different intents at the same moment? What would the API need to make that safe?

Each run reads the same state but creates a plan based on a different intent. One run renames a VLAN and the other renames it back, and each one might delete the ACL entries that the other one adds because they are not in its own intent. As a result, the API ends up with a mix of both intents, depending on which writes arrive last. The check step of one or both runs would report a MISMATCH. Running them again could cause the configuration to keep switching back and forth.

The API could prevent this using a version number (ETag) for the VLAN and ACL lists with If-Match on each write. If there is a write based on an old read, the API rejects it with 412. The second run would then read the latest state again and recheck its intent before applying changes.

## 5. Where are your credentials, and how did you make sure no token or password is in your repository?

The username and password are stored in environment variables (LAB_USERNAME and LAB_PASSWORD), which are set using export in the client container's terminal. sync.py reads them using os.environ, so no password or token is hardcoded in the script. The token only exists in the program's memory and in a shell variable when I used curl. It is never written to a file and the evidence files do not display the token. I also used git grep to check that no token or password is in the repository. The only matches were in the lecturer's provided files (a comment in inventory.py and labapi.py) which contain the shared practice password.

## AI use

I used ChatGPT for guidance throughout the lab. It helped me understand the API concepts, interpret HTTP status codes and understand how idempotency keys and retry mechanisms work. It also helped me review and improve my answers. I ran the commands, tested the scripts, and checked the results myself.