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