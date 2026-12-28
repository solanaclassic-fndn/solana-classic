# Solana Classic operator tools

Check a Linux host, follow a public vote, or compare finalized blocks from two nodes. You can run the examples and tests offline with Python 3.10+ on Linux or macOS. There are no third-party dependencies, wallet prompts or transaction submissions.

## Try the first comparison

```sh
python3 -IBS classic-compare.py examples/left.json examples/right.json
```

The sample nodes are two slots apart. They agree on the hashes at slots 100 and 102 and both record a skip at 101. Try the same comparison with one early disagreement.

```sh
python3 -IBS classic-compare.py examples/left.json examples/fork.json
```

The second command should exit with code 1. The mismatch at slot 100 still matters even though the later block matches. The examples use synthetic data. See [the format and exit codes](COMPARE.md) to compare your own observations.

## Check a public vote

```sh
python3 -IBS classic-check.py observe
```

This command contacts solanaclassic.io. It checks the network genesis, observes finalized progress and looks up at most four distinct recent vote receipts. A valid receipt from another validator allows the search to continue. A conflicting or malformed receipt stops the check. A pass requires the expected validator, matching vote program, finalized slot and ordered Tower history.

The output includes the public transaction link, the root, the latest voted slot and the slot that recorded the vote. The feed and transaction endpoint share one service. This is a consistency check of what that service reports. It cannot establish local replay, continuous uptime or independent control.

## Check a host or an archive

Run the host screen as an unprivileged user on x86-64 Linux with cgroup v2. Replace the dot with an existing path on the filesystem you plan to use.

```sh
python3 -IBS classic-check.py host .
```

The second line of the output says what sets the CPU and memory limits, without printing paths or hostnames.

| Limit | Meaning |
| --- | --- |
| `host` | The machine itself. A larger server is needed to raise it. |
| `cgroup v2` | A quota on this process or on any group above it, such as a container or service limit. |
| `CPU affinity` | The process may use only some of the CPUs. `taskset` or a cpuset can cause this. |

If several apply, the line names the lowest. A quota equal to the host's own capacity is reported as `host`. This line is informational and does not change the checks or the exit code.

A pass covers initial rehearsal resources only. Confirm storage performance, clock synchronization, bandwidth and full production requirements separately. If you already have the official Agave 3.0.14 Linux x86-64 archive, verify the file without extracting or running it.

```sh
python3 -IBS classic-check.py archive agave.tar.bz2
```

The [original v1 files](v1/) are retained to reproduce earlier checks. The top-level checker handles multiple voters in the same feed. Run it for new checks. This project contains no Agave binaries, ledger, validator credentials or peer access. Running a check does not start a node or grant voting rights.

## Contribute

```sh
python3 -IBS -m unittest discover -s tests -v
```

Start with [three small improvements](CONTRIBUTING.md). The tests use synthetic fixtures and need no live node. See [security reporting](SECURITY.md) before sharing a log or issue.

[Operator docs](https://solanaclassic.io/docs#validators) · [Roadmap](https://solanaclassic.io/roadmap) · [MIT license](LICENSE)
