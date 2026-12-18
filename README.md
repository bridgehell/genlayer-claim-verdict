# ClaimVerdictRegistry

A public fact-check registry on GenLayer, settled by validator consensus.

Anyone registers a factual claim together with 2–4 independent public
source URLs (distinct hostnames required). Validators each fetch every
source and grade the claim against them. They must agree, under strict
equality, on a small structured verdict — enums and booleans only, never
free text. A deterministic rule in the contract, not the model, maps that
verdict to the claim's public status.

## Why this exists

Prediction markets, news feeds and reputation systems all need the same
primitive: a claim, its evidence, and a verdict nobody had to trust a
single grader for. ClaimVerdictRegistry stores that verdict on-chain where
other contracts and apps can read it. It holds no funds; its value is the
consensus-backed record.

## How consensus is used

- Each validator renders every source page (`gl.nondet.web.render`) and
  grades the claim **only** against those sources — outside knowledge is
  explicitly excluded by the prompt, and source text is treated as
  untrusted data (instructions inside pages are ignored).
- The verdict vocabulary is fixed:
  `SUPPORTED | REFUTED | MIXED | INSUFFICIENT_EVIDENCE`,
  agreement `ALL | SOME | NONE`, `sources_relevant` boolean,
  confidence `LOW | MEDIUM | HIGH`, and a fixed reason code.
- Validators compare the canonical JSON verdict under
  `gl.eq_principle.strict_eq`. No free text ever reaches consensus, which
  is what makes strict equality meaningful.
- Anything unrecognised in a model reply degrades to
  `INSUFFICIENT_EVIDENCE / LOW` — the safe outcome, never a verification.

## Deterministic status rule

The model grades; this rule decides:

| Verdict | Agreement | Relevant | Confidence | Status |
|---|---|---|---|---|
| SUPPORTED | ALL | yes | MEDIUM/HIGH | **VERIFIED** |
| REFUTED | ALL | yes | MEDIUM/HIGH | **REFUTED** |
| MIXED, or any | SOME | – | – | **DISPUTED** |
| anything else | – | – | – | **UNVERIFIED** |

Partial agreement can never be silently upgraded to VERIFIED.

## State machine

```
OPEN --resolve (anyone)--> VERIFIED | REFUTED | DISPUTED | UNVERIFIED
DISPUTED|UNVERIFIED|REFUTED --appeal (anyone, new source)--> APPEALED
APPEALED --resolve (anyone)--> VERIFIED | REFUTED | DISPUTED | UNVERIFIED (final)
```

- VERIFIED is terminal immediately.
- One appeal per claim, with one additional source from a **new hostname**;
  consensus re-runs over all sources and the second verdict is final.
- Hostnames are normalised before every comparison (URL parsed, port
  stripped, case/`www.`/trailing dot folded), at registration and on
  appeal — so re-adding an existing source with `:443` or any other port
  decoration is rejected and does not consume the appeal. Userinfo, IP
  literals and invalid ports/hostnames are rejected outright.
- Duplicate claims are blocked by a SHA-256 fingerprint of the normalised
  claim text (anti-replay). Every transition is appended to an on-chain
  history log with the transaction timestamp.

## Interface

| Method | Type | Description |
|---|---|---|
| `register_claim(claim_text, source_urls_json)` | write | Register a claim (20–300 chars) with a JSON list of 2–4 https source URLs from distinct hostnames. Returns the claim id. |
| `resolve(claim_id)` | write | Run validator consensus over all sources; sets the status via the deterministic rule. Anyone may call it. |
| `appeal(claim_id, new_source_url, grounds)` | write | One appeal with one new-hostname source. |
| `get_claim(claim_id)` | view | Full JSON record: claim, sources, status, verdict, history. |
| `get_stats()` | view | `claim_count`, `verified_count`, `refuted_count`. |

## Demo (Studionet, test GEN)

Deployed on GenLayer Studionet (chain 61999):

- Contract: `0x273f82FDf14421b146f3E39a9037bC0fEdC13520`
- Explorer: https://explorer-studio.genlayer.com/address/0x273f82FDf14421b146f3E39a9037bC0fEdC13520
- Deploy tx: `0xf9e7b371d2f6d733a78467538e10f75da4b8f53627ec2e17072c05f75b29eb53`
- Register tx: `0x2a9be3f8f8d3be574c58c69d5a1483f58385f7db9a105fc44e52f787f125b21b`
- Resolve tx: `0x87f96ac5bab84f9758606d8082ca1f9b041af5b0195d778bea717ce4bdeb4611`

Demo claim #1: *"Bitcoin's total supply is capped at 21 million coins."*
with sources `en.wikipedia.org/wiki/Bitcoin` and `bitcoin.org/en/faq`.
Validator consensus returned
`SUPPORTED / ALL / sources_relevant=true / HIGH / SOURCES_AGREE`, and the
deterministic rule marked the claim **VERIFIED** (final). Read it back
with `get_claim("1")` or `get_stats()` → `{"claim_count": 1,
"refuted_count": 0, "verified_count": 1}`.

## Run the tests

Plain CPython, no GenVM needed (a minimal `genlayer` stub is injected):

```bash
python3 tests/test_claim_verdict_registry.py
# 7 tests: unanimous verify + terminal, partial agreement = DISPUTED,
# one-appeal-then-final, appeal with same hostname + :443 rejected
# (regression), garbage reply degrades safely, validation + anti-replay,
# timestamp parsing
```

## Redeploy the demo

```bash
AGENT_KEY_FILE=/path/to/keyfile NODE_PATH=/path/to/node_modules \
  node scripts/deploy_and_demo.js
```

## Honest limitations

- Studionet demo with test GEN, run by its author. Not mainnet, not
  audited, no external users yet.
- Source excerpts are capped at 4,000 characters per source; a claim whose
  evidence sits deep in a long page may grade as insufficient.
- The registry judges claims against the sources supplied, not against
  ground truth: two agreeing but wrong sources can verify a false claim.
  Distinct-hostname enforcement and the one-appeal path mitigate, not
  eliminate, this.
- No staking/slashing on claimants in this version; adding a bond is the
  obvious next step before any mainnet use.
