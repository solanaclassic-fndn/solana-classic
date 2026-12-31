# Read a vote receipt

A vote receipt names three kinds of slot. This example is synthetic.

```json
{
  "slot": 432,
  "tower": {
    "root": 400,
    "lockouts": [{ "slot": 430 }, { "slot": 431 }]
  }
}
```

| Field | Slot | Meaning |
| --- | --- | --- |
| `tower.root` | 400 | The history the validator has committed to |
| Last entry in `tower.lockouts` | 431 | The latest slot the validator voted on |
| `slot` | 432 | The block that recorded the vote |

The slots must rise in that order. A validator votes on a block after it is complete, so a vote always lands in a later block than the one it names.

## Change one number

Keep the recording block at 432 and change only the last voted slot.

| Voted slot | Result | Why |
| --- | --- | --- |
| 431 | Accepted | The vote names an earlier block |
| 432 | Rejected | The vote names the block that is still recording it |
| 433 | Rejected | The vote points ahead of the block that records it |

`classic-check.py observe` stops with `Unexpected Tower history.` for both rejected rows. The explorer leaves out the vote card. A parser of your own should reject both.

The check passes when the slots are in order. That alone does not show the vote was correct, or that the validator replayed the block. Run the same three cases offline from this directory.

```sh
python3 -IBS -m unittest discover -s tests -k test_vote_example -v
```
