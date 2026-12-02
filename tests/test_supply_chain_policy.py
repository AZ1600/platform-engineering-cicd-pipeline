"""Regression checks for the CI/CD supply-chain security contract.

These checks use only Python's standard library and make no AWS calls.
They verify intentionally fixed invariants, not arbitrary YAML syntax.
"""

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPO = "AZ1600/platform-engineering-cicd-pipeline"
REGISTRY_REPO_ARN = (
    "arn:aws:ecr:eu-west-2:808101329332:repository/platform-engineering-cicd"
)


def read(relative_path):
    return (ROOT / relative_path).read_text(encoding="utf-8")


def top_level_section(document, name):
    """Return the literal text of a top-level YAML mapping's section.

    This intentionally matches only our checked-in workflow format. It is not
    a general YAML parser. An unexpected layout fails closed rather than
    silently granting a safety check.
    """
    match = re.search(rf"(?m)^{re.escape(name)}:\s*$", document)
    if match is None:
        raise AssertionError(f"Missing top-level YAML key: {name}")
    following = document[match.end():]
    next_key = re.search(r"(?m)^\S[^\n]*:\s*(?:\n|$)", following)
    return following[:next_key.start()] if next_key else following


class SupplyChainPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validation = read(".github/workflows/validate-container.yml")
        cls.publishing = read(".github/workflows/ci.yml")
        cls.dockerfile = read("Dockerfile")
        cls.trust = json.loads(read("aws/github-oidc-trust-policy.json"))
        cls.ecr = json.loads(read("aws/ecr-publish-policy.json"))

    def test_ecr_publish_is_manual_only(self):
        triggers = top_level_section(self.publishing, "on")
        self.assertRegex(triggers, r"(?m)^  workflow_dispatch:\s*$")
        self.assertNotRegex(triggers, r"(?m)^  (?:push|pull_request|schedule|workflow_run|repository_dispatch):")

    def test_publisher_has_minimum_github_permissions(self):
        permissions = top_level_section(self.publishing, "permissions")
        expected = {"contents": "read", "id-token": "write", "attestations": "write"}
        actual = dict(re.findall(r"(?m)^  ([\w-]+):\s*(\w+)\s*$", permissions))
        self.assertEqual(actual, expected)

    def test_pr_validation_cannot_request_aws_oidc(self):
        triggers = top_level_section(self.validation, "on")
        permissions = top_level_section(self.validation, "permissions")
        self.assertRegex(triggers, r"(?m)^  pull_request:\s*$")
        self.assertRegex(permissions, r"(?m)^  contents: read\s*$")
        self.assertNotIn("id-token: write", permissions)
        self.assertNotIn("attestations: write", permissions)

    def test_external_actions_are_commit_pinned(self):
        for path, document in (
            ("validate-container.yml", self.validation), ("ci.yml", self.publishing)
        ):
            actions = re.findall(r"(?m)^\s*-?\s*uses:\s*(\S+)", document)
            self.assertTrue(actions, f"No third-party actions found in {path}")
            for action in actions:
                with self.subTest(workflow=path, action=action):
                    self.assertRegex(action, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")

    def test_oidc_trust_is_scoped_to_main_and_aws_sts(self):
        statements = self.trust["Statement"]
        self.assertEqual(len(statements), 1)
        statement = statements[0]
        self.assertEqual(statement["Effect"], "Allow")
        self.assertEqual(statement["Action"], "sts:AssumeRoleWithWebIdentity")
        self.assertEqual(statement["Principal"], {
            "Federated": "arn:aws:iam::808101329332:oidc-provider/token.actions.githubusercontent.com"
        })
        conditions = statement["Condition"]
        self.assertEqual(set(conditions), {"StringEquals"})
        self.assertEqual(conditions["StringEquals"], {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": f"repo:{REPO}:ref:refs/heads/main",
        })

    def test_ecr_push_permissions_are_repository_scoped(self):
        statements = self.ecr["Statement"]
        self.assertEqual(len(statements), 2)
        token_grants = [s for s in statements if "ecr:GetAuthorizationToken" in s["Action"]]
        self.assertEqual(len(token_grants), 1)
        self.assertEqual(token_grants[0]["Action"], ["ecr:GetAuthorizationToken"])
        self.assertEqual(token_grants[0]["Resource"], "*")
        for statement in statements:
            self.assertEqual(statement["Effect"], "Allow")
            if statement is token_grants[0]:
                continue
            self.assertEqual(statement["Resource"], REGISTRY_REPO_ARN)
            self.assertNotIn("*", " ".join(statement["Action"]))
            self.assertIn("ecr:PutImage", statement["Action"])

    def test_published_image_uses_commit_sha_and_ecr_digest(self):
        self.assertIn('IMAGE_TAG: ${{ github.sha }}', self.publishing)
        self.assertIn('aws ecr describe-images', self.publishing)
        self.assertIn('sha256:[0-9a-f]{64}', self.publishing)
        self.assertEqual(
            self.publishing.count('subject-digest: ${{ steps.push.outputs.image_digest }}'), 2
        )
        self.assertEqual(
            self.publishing.count('subject-name: ${{ steps.push.outputs.image_name }}'), 2
        )
        self.assertIn('sbom-path: sbom.cdx.json', self.publishing)
        self.assertNotIn('IMAGE_TAG: latest', self.publishing)

    def test_image_has_digest_pin_and_nonroot_identity(self):
        self.assertRegex(self.dockerfile, r"(?m)^FROM\s+\S+@sha256:[a-f0-9]{64}$")
        self.assertRegex(self.dockerfile, r"(?m)^USER\s+101:101\s*$")
        self.assertRegex(self.dockerfile, r"(?m)^EXPOSE\s+8080\s*$")

    def test_pr_workflow_exercises_hardened_runtime(self):
        for guardrail in (
            '--read-only', '--cap-drop ALL', 'no-new-privileges:true',
            'id -u', 'id -g', '--severity HIGH,CRITICAL',
            '--exit-code 1', 'curl', 'grep --fixed-strings'
        ):
            with self.subTest(guardrail=guardrail):
                self.assertIn(guardrail, self.validation)


    def test_publish_security_gate_runs_before_push(self):
        build = self.publishing.index(
            "- name: Build Docker image"
        )
        gate = self.publishing.index(
            "- name: Pre-publish vulnerability security gate"
        )
        push = self.publishing.index(
            "- name: Push Docker image to Amazon ECR"
        )
        self.assertLess(build, gate)
        self.assertLess(gate, push)

    def test_publish_security_gate_enforces_vulnerability_policy(self):
        gate = self.publishing.split(
            "- name: Pre-publish vulnerability security gate", 1
        )[1].split("      - name:", 1)[0]

        for control in (
            "--scanners vuln",
            "--severity HIGH,CRITICAL",
            "--ignore-unfixed",
            "--exit-code 1",
            "$ECR_REGISTRY/$ECR_REPOSITORY:$IMAGE_TAG"
        ):
            self.assertIn(control, gate)

        self.assertRegex(
            gate, r"aquasec/trivy:\S+@sha256:[a-f0-9]{64}"
        )
        self.assertNotIn("continue-on-error", gate)
        self.assertNotIn("|| true", gate)
        self.assertNotIn("        if:", gate)


if __name__ == "__main__":
    unittest.main()
