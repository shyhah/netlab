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

## AI use

(To be completed with the assignment.)