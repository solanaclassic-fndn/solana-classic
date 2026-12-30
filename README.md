# Solana Classic

[Solana Classic](https://solanaclassic.io/) runs its own ledger. This repository contains the web client, wallet, HTTP handlers and onchain programs for the bridge, launchpad and markets. It also includes read-only tools for people who want to check what validators report.

[Documentation](https://solanaclassic.io/docs) · [Explorer](https://solanaclassic.io/explorer) · [Markets](https://solanaclassic.io/markets) · [Build instructions](BUILD.md)

## Start contributing in two minutes

Try comparing two nodes with the included sample data. Python 3.10+ is enough.
No wallet, funds, network connection or running validator is needed.

```sh
cd tools/operator
python3 -IBS classic-compare.py examples/left.json examples/right.json
python3 -IBS -m unittest discover -s tests -v
cd ../..
```

The sample nodes agree on two blocks and one skipped slot. Replace `right.json` with `fork.json` to see how the checker reports an earlier disagreement even when the last block matches. [Choose a first contribution](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

## Run the client

Use Node.js 24 and pnpm 10.34.7. From the repository root, install the workspace and the two packages with their own lockfiles.

```sh
pnpm install --frozen-lockfile
npm ci --prefix packages/launch-tools
npm ci --prefix apps/web/harbor
npm run dev
```

Open [localhost on port 4277](http://127.0.0.1:4277). The first run downloads the artwork from solanaclassic.io and verifies its checksum. [BUILD.md](BUILD.md) covers offline assets, testing, production builds and server configuration.

## Source map

| Path | Contents |
| --- | --- |
| [Operator tools](tools/operator) | Host checks, vote observation and offline finalized block comparisons |
| [Satellite payment model](tools/satellite) | Offline model of a lost receipt, a relay restart and a retry |
| [Web client](apps/web/harbor/src) | Wallet screens, markets, launchpad, bridge, explorer and Studio |
| [HTTP routes](apps/web/harbor/release/api) | Client requests to the network, bridge and market services |
| [Swap handler](apps/api/src/solc-swap-api.ts) | SOL and SOLC quote and transaction handling |
| [Wallet](wallet/src) and [shared packages](packages) | Wallet utilities, network configuration and transaction helpers |
| [Bridge](bridge/program) and [dual markets](dual/program) | Onchain bridge and paired market programs |
| [Launchpad](launchpad/program) and [SOL pair](sol-pair/program) | Onchain launch and trading programs |

Classic mainnet and Studio devnet use separate ledgers. Check the network and asset before signing a transaction. Studio credits have no mainnet value.

## Scope of this release

The public history starts with a reviewed source snapshot. The client and program sources
are based on the December 23, 2026 checkout. The operator tools include later work.
The repository omits the private deployment history, service credentials, operator
packages, token catalogs and live infrastructure configuration. It does not contain
a validator fork or the hosted settlement service. See [BUILD.md](BUILD.md) for the
configuration required by self-hosted services.

The only token mint published as a literal here is the SOLC mint on Solana, pinned in
[network configuration](packages/config/src/bridge.ts). Native SOLC has no mint on Classic.
The code retains public program IDs, network hashes, pool accounts and the public
authority addresses that the programs verify. It contains no signing material.

See the [license](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
