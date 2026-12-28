# Compare finalized blocks on Solana Classic

Two operators can use this offline checker to see whether their nodes reported the same finalized block hashes at the same slots. It uses Python 3.10 or newer and the standard library. It makes no network requests and never needs a wallet or a validator keypair.

## Try a comparison

From `tools/operator`, run the two synthetic examples.

```sh
python3 -IBS classic-compare.py examples/left.json examples/right.json
python3 -IBS classic-compare.py examples/left.json examples/fork.json
```

The first pair agrees at slots 100 and 102. Both report a skip at 101. Only the left sample reports slot 105 and only the right sample reports slot 103, so each sample has one exclusive slot. Their finalized heads differ by two slots. The second pair disagrees at 100, even though both report the same hash at 102. The second command deliberately exits with code 1. All example identities and block observations are synthetic.

## Prepare observations

Each operator should use their own trusted node. Agree on an observation window and take readings close together. Verify the two expected public node identities through a separate trusted channel. Pick overlapping slots at or below the lower finalized head.

Export the following fields into one UTF-8 JSON file per node, following [the sample](examples/left.json). Copy only the listed values. Keep RPC URLs, headers, credentials, key files, logs and transaction data out of the files and public issues.

| Field | Source |
| --- | --- |
| `identity` | `getIdentity` → `result.identity` for this node |
| `genesisHash` | `getGenesisHash` → `result`, the [Classic mainnet genesis](v1/network.json) |
| `finalizedSlot` | `getSlot` with `commitment` set to `finalized` → integer `result` |
| `blocks` | A strictly increasing array of slot observations, each in one of the two forms below |

- For a finalized block, use `{"slot":100,"blockhash":"8hjRUoRFsagm78XRrdqPycsSzznuafNgy79FKB6HvN1N"}`. Use the requested slot and `result.blockhash` from `getBlock` at finalized commitment. Request `transactionDetails` set to `none` and `rewards` set to `false` to minimize returned data.
- For an independently confirmed skipped slot, use `{"slot":101,"skipped":true}`. A missing response, `null`, a pruned block or an RPC error cannot establish a skip. Omit unknown slots or repeat the observation.

Each file must be a regular file of at most 1 MiB with 1 to 4,096 rows. Symlink inputs, extra or duplicate fields, duplicate slots, rows above the finalized head, and non-integer or out-of-range slots are rejected. Slots are unsigned 64-bit integers. The two identities must differ. Every identity and block hash must decode to exactly 32 bytes in Base58.

## Interpret the result

Only shared slots affect the comparison status. `leftOnlySlots` and `rightOnlySlots` count slots reported by just the left or right sample, respectively. A confirmed skip counts as a reported slot. If the other sample has no entry for that slot, it contributes neither a matching skip nor a conflict. Slots absent from both samples are never counted.

The checker compares the intersection of the reported slots. It returns one JSON object on standard output and signals the outcome with an exit code.

| Exit | `status` | Meaning |
| --- | --- | --- |
| 0 | `match` | At least one matching block hash and no disagreement at shared slots |
| 1 | `fork` | At least one reported hash differs for the same finalized slot |
| 1 | `slot_conflict` | One side reports a block where the other reports a skip, with no hash mismatches |
| 2 | `invalid` | A file failed validation or the same identity was used twice |
| 3 | `no_overlap` | No shared slots |
| 3 | `skipped_only` | Every shared slot is a skip on both sides |

`leftFinalizedSlot` and `rightFinalizedSlot` are the two reported heads. `headGap` is their absolute difference, which can include sampling delay. `sharedSlots` counts every common row. `matchingBlocks` excludes `matchingSkipped`. `highestMatch` is the highest agreeing block or `null`. `hashMismatches` and `skipConflicts` list every disputed slot, including when both kinds occur. Malformed command-line arguments produce standard usage text and exit 2.

On a disagreement, stop the onboarding decision and verify the data at the source. A `fork` result describes conflicting input. Incorrect exports, stale sources or mistaken identity can also cause it. Preserve evidence privately and repeat the same finalized queries independently. Never reset either ledger based on this comparison.

For replay progress, compare several fresh pairs over time. Check whether both heads and the highest common matching block advance and whether the gap shrinks. A single match can be old. These files are unsigned observations and cannot establish operator independence, continuous sync, validator health or voting eligibility.

## Run the offline tests

```sh
python3 -IBS -m unittest discover -s tests -v
```

The v1 regression tests preserve the original public checker byte for byte. Its `observe` command samples a public feed and may reject a valid sample if the first vote comes from another node. The comparison tool uses separate, manually supplied observations.
