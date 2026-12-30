# Recover a payment when its receipt is lost

A sender pays over a link that can lose messages. The payment lands, the receipt never arrives, and the relay restarts. The sender cannot tell this apart from a payment that never landed, so it sends the same bytes again. This offline model checks that the retry returns the original outcome and never credits twice.

It needs Python 3.10 or newer and the standard library. It makes no network requests, moves no funds and uses only synthetic keys.

## Try it

```sh
python3 -IBS tools/satellite/receipt-recovery.py
python3 -IBS -m unittest discover -s tools/satellite/tests -v
```

The first command starts a relay process, ends it abruptly, then sends the same payment to two new relay processes. It does this for each point below and exits 0 only if every retry recovers. Use `--stop credited` to run one point.

| Stopped at | Credits before the retry | After the retry |
| --- | --- | --- |
| `received`: the payment was checked, nothing applied | 0 | 1 credit |
| `crediting`: the credit was written, not committed | 0 | 1 credit |
| `credited`: the credit was committed, no receipt saved | 1 | same credit, receipt rebuilt |
| `saved`: the receipt was saved, not sent | 1 | same credit, saved receipt |
| `reply`: the receipt was sent and lost | 1 | same credit, saved receipt |

## What makes it work

1. **The credit and the record that the payment was used commit together.** The record is keyed by sender and nonce and holds the outcome, amount and height.
2. **The receipt is built only from that record.** A relay that lost its own files can produce the same bytes again.
3. **An outcome is final.** A refused or expired payment stays that way, even if the sender is funded later. A credited payment returns its credit even when the retry arrives after expiry.
4. **The retry is the same payment.** Another payment that reuses the nonce is refused. The sender accepts a receipt only for the exact bytes it sent.

The tests also run two deliberately broken ledgers. One does not record that a payment was used, and the model shows two credits. The other blocks the second credit but cannot say how the first one ended, so the sender never learns the outcome.

## Limits

- The message layout is our own. A payment is 132 bytes and a receipt 85 bytes. These are not the emulator messages described in issue #10.
- HMAC stands in for signatures because the standard library has no Ed25519. The relay therefore holds the sender's key here, which a real relay must never do.
- SQLite stands in for the chain, with one relay handling one request at a time. Forks, rollbacks before finality, fees and concurrent relays are not modeled.
- The ledger records refusals and expiries as well as credits. A failed Solana transaction does not keep its account changes, so an on-chain version needs another way to make those outcomes final.
- Ending a process does not test power loss or disk corruption. Losing the ledger is not covered.
