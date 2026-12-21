# AC-FMOD-003

Covers: R-FMOD-003
Kind: generated-test

```gherkin
Given a manifest with an entity thing (id bigint not null, label string(3) with accepted value "a", qty decimal(10,0), seen timestamp_tz) and an Api with a list endpoint list_thing of the columns ["label", "qty", "seen", "id"]
When the class list_thing_row validates {"label": "longer", "qty": Decimal("5"), "seen": an aware datetime at 10:00 -05:00, "id": 1}, and one with label, qty and seen None
Then its JSON has the keys in that order, qty 5 as a number and seen ending "15:00:00Z", and the second is accepted; and id None is refused
```
