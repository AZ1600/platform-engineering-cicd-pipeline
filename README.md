# Platform Engineering CI/CD Pipeline

[![Validate container](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/workflows/validate-container.yml/badge.svg)](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/workflows/validate-container.yml)

**Secure container delivery, automated security gates and verifiable software supply-chain evidence.**

This portfolio project uses GitHub Actions, Docker, Hadolint, Trivy, CycloneDX, AWS IAM/OIDC and Amazon ECR to demonstrate the controls involved in building, validating and publishing a container image. The workload is a small static NGINX application; the focus is the delivery platform rather than application complexity.

## Latest verified results

[Validate container #31](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/runs/51335371993) passed on 23 December 2026 for [PR #25](https://github.com/AZ1600/platform-engineering-cicd-pipeline/pull/25).

| Check | Result |
| --- | --- |
| Python tests | 27 passed (11 supply-chain, 8 SBOM, 8 runtime) |
| CycloneDX inventory | 72 components passed the shared inventory checks |
| Running NGINX container | HTTP smoke test and PID 1 identity, privilege and mount checks passed |

In a separate local Docker test, I omitted `--read-only` on a network-isolated container. The validator detected the writable root mount and exited with code 1. The passing CI run exercised the hardened configuration. ECR publication and signing remain unverified for this revision.

## Earlier validation evidence

| Control | Evidence (2 December 2026) |
| --- | --- |
| Supply-chain policy regression tests | 11/11 passed |
| Dockerfile lint and image build | Passed |
| Trivy vulnerability gate | 0 fixable HIGH or CRITICAL findings |
| CycloneDX SBOM | 72 components; generated, validated and uploaded |
| Non-root and hardened runtime tests | Passed |
| HTTP smoke test | Passed |
| Dependabot | GitHub Actions automation verified: three dependency update PRs created; Docker execution pending verification |
| AWS ECR publication and signed attestations | Previously demonstrated; revalidation of the upgraded workflow deferred |

[2 December CI run](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/runs/46891059411) · [CycloneDX 1.7 evidence snapshot](docs/evidence/sbom.cdx.json) · [Engineering troubleshooting record](docs/troubleshooting.md)

The vulnerability result is point-in-time and limited to the configured scan policy; it is not a claim that the image has no vulnerabilities of any severity.

## Architecture

Two workflows deliberately separate unprivileged pull-request validation from AWS-authenticated publishing.

```mermaid
flowchart TD
    DEV[Developer] --> PR[Pull request]
    DEP[Dependabot: weekly updates] --> PR

    subgraph VALIDATION[PR validation - no AWS credentials]
        T[Policy and SBOM regression tests] --> L[Hadolint and Docker build]
        L --> S{Trivy security gate}
        S -->|Fail| F[Stop validation]
        S -->|Pass| B[Generate and validate CycloneDX SBOM]
        B --> A[Upload SBOM artifact]
        A --> R[Non-root, hardened runtime and HTTP tests]
    end
    PR --> T
    R --> M[Review and merge to main]

    subgraph PUBLISH[Manual ECR publication - AWS required]
        O[GitHub OIDC and AWS STS] --> E[ECR login]
        E --> I[Build Git-SHA-tagged image]
        I --> G{Pre-publish Trivy gate}
        G -->|Fail| X[Stop publication]
        G -->|Pass| SB[Generate, validate and upload SBOM]
        SB --> P[Push image to Amazon ECR]
        P --> D[Resolve ECR SHA-256 digest]
        D --> BP[Signed build provenance]
        D --> SA[Signed SBOM attestation]
        SB -. SBOM content .-> SA
    end
    M -->|Manual dispatch| O
    classDef gate fill:#dcfce7,stroke:#16803d,color:#14532d;
    classDef stop fill:#fee2e2,stroke:#b91c1c,color:#7f1d1d;
    class S,G gate;
    class F,X stop;
```

The publishing path shows the configured workflow, not a newly verified AWS execution. PR checks are reviewed before merge; this diagram does not assert that GitHub branch protection or required checks are currently enforced.

## Pull-request security validation

[`.github/workflows/validate-container.yml`](.github/workflows/validate-container.yml) runs on pull requests or manual dispatch. It uses an explicit `ubuntu-24.04` runner and `contents: read` permissions, without AWS OIDC or attestation-write permissions.

1. Run the Python supply-chain policy regression suite.
2. Lint the Dockerfile using digest-pinned Hadolint and build the test image.
3. Scan the image with digest-pinned Trivy. A matching vulnerability fails the workflow.
4. Generate a CycloneDX SBOM, check JSON structure, format, specification version and nonempty named components, and upload the artifact for 30 days.
5. Verify UID/GID `101`, run a hardened container, and test the HTTP application response.
6. Inspect the running container with `python3 scripts/check_runtime.py`. The check reads PID 1 status and mount information after the HTTP test. It requires UID/GID 101, no new privileges, empty effective, permitted and bounding capability sets, a read-only root and a writable tmpfs at `/tmp` with `noexec` and `nosuid`. Missing required evidence fails the step.
7. Collect container logs on failure and remove the test container even if validation fails.

The SBOM checks are structural checks, not full CycloneDX JSON Schema validation.

## Container hardening and vulnerability remediation

The [Dockerfile](Dockerfile) uses a digest-pinned unprivileged NGINX base image. Build-time UID/GID `0:0` is used to install security updates, and the final image runs as UID/GID `101:101` on port 8080.

Runtime validation uses a read-only root filesystem, dropped Linux capabilities (`--cap-drop ALL`), `no-new-privileges` and a restricted memory-backed `/tmp`.

Trivy's blocking policy is:

```text
--scanners vuln
--severity HIGH,CRITICAL
--ignore-unfixed
--exit-code 1
```

### Remediation case study

During development, the original pinned image failed vulnerability scanning. Refreshing the NGINX base image removed the reported critical findings, but a subsequent scan still reported seven high-severity findings across BusyBox and OpenSSL packages. The image was updated with minimum fixed-version requirements for `busybox`, `busybox-binsh`, `ssl_client`, `libcrypto3` and `libssl3`. A numeric build user also resolved Hadolint rule DL3066.

The resulting [validation run](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/runs/46879330789) passed the vulnerability gate, non-root checks, hardened runtime and HTTP smoke test without disabling the gate.

The base image digest fixes the starting image, but live Alpine package repositories and minimum version constraints mean the overall build is not fully reproducible. This is why the publishing workflow scans its own rebuilt image before pushing.

## AWS authentication and publishing

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) is manually dispatched. The checked-in IAM trust policy restricts AWS role assumption to this repository's `main` branch and the AWS STS audience. GitHub Actions exchanges its OIDC identity for short-lived AWS credentials instead of storing long-lived access keys.

The [IAM trust policy](aws/github-oidc-trust-policy.json) and [ECR permissions policy](aws/ecr-publish-policy.json) document the intended least-privilege configuration. ECR authentication requires `ecr:GetAuthorizationToken` on `*`; the listed image publishing operations are scoped to the designated ECR repository. These files are policy definitions, not proof of the current live AWS configuration.

The publishing workflow logs in to ECR, builds a commit-SHA-tagged image, scans that image, generates and validates its SBOM, uploads the SBOM, and pushes the image only after preceding steps succeed. It then queries ECR for the authoritative digest, validates the SHA-256 format, and generates signed build provenance and SBOM attestations bound to the same digest.

Git-SHA tags and content digests support artifact traceability. ECR tag immutability, scan-on-push and encryption were documented in the earlier project configuration; the current AWS account is unavailable for revalidation.

### Previously recorded AWS evidence

The original project documentation recorded the following successful publication evidence. These values describe an earlier build, not the latest upgraded PR image.

| Evidence | Historical value |
| --- | --- |
| Git-SHA image tag | `ebdc23381190227e46d84259be746b106c33b19c` |
| ECR image digest | `sha256:2373ce5dd52054f67b2ee81eff4028c09daf7c092e85baedbbd5f1c47753b260` |
| SBOM component count | 71 |
| Build provenance attestation ID | `52871120` |
| SBOM attestation ID | `52871128` |

The original documentation records Sigstore signing and Rekor transparency-log recording. [Historical ECR screenshot](docs/screenshots/ecr-image.png) and [workflow screenshot](docs/screenshots/github-actions-success.png) are retained. Live publishing, the new pre-publish gate and signed attestations still need end-to-end revalidation on the upgraded workflow.

## Software supply-chain evidence

The PR pipeline now produces a downloadable CycloneDX SBOM even when AWS is unavailable. The repository preserves a dated inventory independently of GitHub Actions artifact retention:

- [Permanent CycloneDX 1.7 snapshot](docs/evidence/sbom.cdx.json): 72 components, generated 2 December 2026 at 13:01:05 UTC.
- [Source validation run](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/runs/46886910065).
- [Security remediation run](https://github.com/AZ1600/platform-engineering-cicd-pipeline/actions/runs/46879330789).

The checked-in SBOM is a point-in-time inventory of the test image, not a live inventory of ECR or an attested production release. Fresh SBOMs are generated by subsequent PR validation runs.

## Runtime verification

The eight tests in `tests/test_runtime.py` use sample Linux process data and check workflow ordering. Run them with the unit test command below. To verify a real container, use the Validate container workflow and inspect the **Verify running container security settings** step. The script targets the Linux container named `platform-cicd-test` while it is running. It checks PID 1 and two mounts only. The publishing workflow is unchanged.

## Shared inventory check

Both workflows run `python3 scripts/validate_sbom.py sbom.cdx.json` before upload. Publication also requires this step before the image push. A valid inventory has the CycloneDX format, a nonblank string specification version and at least one component. Every component must have a nonblank string name. These are minimum inventory checks. Full schema validation and verification of image contents are outside their scope.

Try the saved example locally with `python3 scripts/validate_sbom.py docs/evidence/sbom.cdx.json`. Eight tests in `tests/test_sbom.py` cover valid and invalid inventories and workflow ordering.

## Automated policy tests and dependency maintenance

The Python standard-library test suite checks 11 repository policy invariants, including manual-only publishing, restricted GitHub permissions, IAM trust and ECR scope, action pins, image identity, runtime guardrails and the ordering and enforcement configuration of the pre-publish vulnerability gate.

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

These are targeted repository regression checks, not a general YAML parser, IAM simulator or end-to-end publishing test.

[Dependabot configuration](.github/dependabot.yml) schedules weekly GitHub Actions and Docker version updates on Monday at 09:00 Europe/London, with up to five open version-update PRs per ecosystem. Review updates and CI results before merging. Shell-invoked scanner images and Alpine package updates still require maintenance; GitHub Actions update execution has been verified through Dependabot PRs #17, #18 and #19; Docker update execution remains pending verification.

## Repository structure

```text
.github/
  dependabot.yml
  workflows/
    ci.yml
    validate-container.yml
aws/
  ecr-publish-policy.json
  github-oidc-trust-policy.json
docs/
  evidence/sbom.cdx.json
  screenshots/
  troubleshooting.md
src/index.html
tests/test_supply_chain_policy.py
.dockerignore
.gitignore
Dockerfile
README.md
```

## Run locally

Prerequisites: Git, Python 3 and a running Docker engine (such as Docker Desktop). No AWS account is required for local validation.

```bash
git clone https://github.com/AZ1600/platform-engineering-cicd-pipeline.git
cd platform-engineering-cicd-pipeline
python3 -m unittest discover -s tests -p 'test_*.py' -v
docker build --tag platform-cicd:local .
docker run --rm platform-cicd:local id -u
docker run --rm platform-cicd:local id -g
```

Expected UID and GID: `101` and `101`.

```bash
docker run --detach --name platform-cicd-local \
  --publish 8080:8080 --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --tmpfs /tmp:rw,noexec,nosuid,size=16m \
  platform-cicd:local

curl --fail --silent --show-error --retry 10 --retry-delay 2 \
  --retry-all-errors http://localhost:8080

docker rm --force platform-cicd-local
```

The HTTP response should contain `Platform Engineering CI/CD Pipeline`.

For the exact pinned linting, vulnerability scanning and SBOM commands, see the [validation workflow](.github/workflows/validate-container.yml). On macOS, use a Docker engine that is running and supports the required container architecture.

## Scope and next steps

This repository demonstrates secure build, validation, identity, publication and artifact evidence. It does not automatically deploy to ECS, EKS or another production runtime.

Next steps include revalidating the upgraded AWS publishing flow, verifying attestations before deployment, confirming Docker dependency update execution, introducing infrastructure as code for ECR/IAM, and adding deployment environments, rollback and observability controls.

## Skills demonstrated

Platform engineering · DevSecOps · GitHub Actions · Docker · Linux container hardening · AWS IAM/OIDC/STS/ECR · vulnerability remediation · CycloneDX SBOMs · build provenance · artifact attestations · automated policy regression testing · dependency maintenance · engineering troubleshooting.

## Author

Olawale Azeez — Cloud & Platform Engineer
