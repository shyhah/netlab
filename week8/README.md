# Week 8 lab: Model-driven programmability with YANG

## 1. Why is an interface's `type` an identityref, not an enumeration? What can IANA do without changing `ietf-interfaces`?

An enumeration's values are fixed inside the module, so adding a new interface type would require changing `ietf-interfaces`. An identityref can use identities defined in other modules. The interface types are defined in `iana-if-type.yang` (`ethernetCsmacd` at line 163). This allows IANA to add new interface types to iana-if-type at any time without changing `ietf-interfaces`. Vendors can also define their own identities.

## 2. Why is IPv4 added to interfaces by a separate module's `augment`, rather than written into `ietf-interfaces`?

Not every interface needs an IP address (a layer 2 switch port does not). Therefore, `ietf-interfaces` stays general while `ietf-ip` uses `augment` to add IPv4 and IPv6 nodes to the interface list. This allows both modules to be maintained and implemented separately. A device only needs to support the modules it uses. The tree shows this with the `ip:` prefix and the RESTCONF URL uses `ietf-ip:ipv4`.

## 3. `interfaces.json` is valid as configuration and invalid as a device's full data. What's missing, and who supplies it?

The required operational data is missing, including `admin-status`, `oper-status`, `if-index`, and statistics such as `discontinuity-time` for each interface. These are `config false`, meaning the operator cannot set them. The device supplies these values, which appear in the operational datastore.

## 4. Which mistakes does `pyang --strict` find, and which only `yanglint`? Why can't pyang find the second kind?

`pyang --strict` checks the YANG module itself (its syntax, types, imports, paths and the YANG rules). `yanglint` checks whether the data follows the YANG model. It can detect:

- Values out of range (VLAN 5000 and prefix length 33)

- Invalid patterns ("Guest WiFi")

- Leafrefs pointing to items that do not exist (VLAN 99)

- Violated `must` expressions (a secured network without a passphrase)

- Missing keys or mandatory nodes. 

pyang cannot detect these data errors because it checks the module, not the actual configuration data.

## 5. Which breaking change did `--check-update-from` miss? What would have caught it?

It missed narrowing passphrase length from 8-63 to 12-63 characters. It reported `COMPATIBLE` but an old passphrase with 8-11 characters is now rejected, which breaks existing configurations. YANG's update rules (RFC 7950 section 11, the lecture's table in Part 6) say a length and range restrictions should only be expanded, not narrowed. A manual review or testing data that was valid in the old version (an 8-character passphrase) against the new version using `yanglint` would have caught this issue.

# Week 8 assignment: give your intent a schema

## 1. Which rules could you not express in YANG, or only awkwardly? Where should they live instead, and why there?

The host bits rule could not be expressed in YANG model. For example, my model accepts `10.40.40.5/24` because `inet:ipv4-prefix` checks the prefix format but does not ensure that the host bits are zero. However, the lab API rejects it with 422 ("src must be a network in CIDR form") because Python's `ipaddress` module checks it (evidence/hostbits.txt).

The address rule was only expressed awkwardly. To restrict addresses to 10.40.0.0/16, I used a pattern that checks whether the address starts with 10.40 and has a prefix length between 16 and 32. This is not a proper check that one network is inside another. Making the description unique was also a trick because I used it as the list key, which makes it required and unique.

The host bits check should be handled by the API because the server is responsible for validating what gets applied. This also ensures that every client follows the same rule, even if it does not validate against the YANG model. It is easier to perform this type of bit calculation in code than in a schema.

## 2. Your address rule is about your own block. How would one model, shared by the whole class, express "addresses from the owner's block"?

The model could make `student-id-last4` mandatory and check each address against it with a `must` instead of a fixed pattern. For example, on each ACL entry:

`must "starts-with(src, concat('10.', number(substring(../student-id-last4, 3)), '.'))"`

`substring` takes the last two digits while `number` turns "07" into 7. For example, my ID : 1940 gets 10.40. I tested this using my intent file. It passed with my correct address block while an address starting with 10.41 was rejected. 

## 3. In Week 7's lab API, which data would be `config false` if it had a YANG model? Name three things.

- Audit log : Records the writes made by the API.
- ACL entry ID : The server chooses it, not the client.
- Device inventory : Contains the 240 devices which are read-only data supplied by the API.

## 4. Week 7's API answered a bad VLAN with a 422. If the API validated against your model, what would that answer tell the client that it can't now?

The current 422 response only gives a sentence for the first problem it finds. With YANG model validation, the API could provide more detailed information, such as the exact path of the invalid node (/wic2005-intent:intent/vlan/id), the violated rule (the allowed range is 2-4094), and other validation errors. The client could also validate its configuration against the same published YANG model before sending it to the server to detect errors earlier.

## 5. Which change in G4 would break your `sync.py`, or someone else's client, and why didn't yours?

Making `protocol` mandatory (the scratch change) would break any client whose intent leaves protocol out and rely on the default value `any`. Their intent would now be rejected. pyang detected this change and reported that the default any was illegally removed and mandatory true was illegally added. My revision 2 only adds an optional `log` leaf with a default value, so every intent that was valid before is still valid. My `sync.py` also only reads the six ACL fields it already knows, so adding a new field does not affect its requests.

## 6. Your network later gains a measured value for each entry, such as the round-trip time to a server. Is it configuration or state? How is that marked in YANG, and which NMDA datastore would you read it from?

It is state because the network measures the value automatically rather than allowing users to configure it. In YANG, it is marked `config false` and appears as `ro` in the tree. I would read this value from the operational datastore (`<operational>`), not from running datastore (`<running>`).

## AI use

I used ChatGPT for guidance throughout the lab and assignment. It helped me understand YANG, pyang, yanglint, NMDA datastores and model versioning. It also helped me write the YANG modules, suggest code for the scripts, prepare test files, and review my answers. I ran all the commands myself, collected the evidence, checked the results and reviewed my answers based on my own lab outputs.