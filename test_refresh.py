"""Exercise both app boundaries and the publish path without touching GitHub."""

import base64
from contextlib import redirect_stdout, nullcontext
from io import StringIO
import json
import os
import subprocess
from unittest import TestCase
from unittest.mock import Mock, patch

from github_api import ApiError, App, GitHub, app_jwt
from refresh import Target, configure, inventory, main, profile_files, publish, refresh, snapshot
from simple import START, END


ORG = {"login": "example", "type": "Organization", "id": 42}
PROFILE = {"name": ".github", "owner": ORG, "full_name": "example/.github", "id": 300,
           "visibility": "public", "archived": False, "default_branch": "main"}
PROJECT = dict(PROFILE, name="alpha", id=101, full_name="example/alpha",
               pushed_at="2026-02-04T14:30:00Z", updated_at="2026-02-04T14:30:00Z",
               visibility="private")
TARGET = Target("example", 42)
CUTOFF = "2026-02-06"
BASE = "1" * 40
AFTER = "2" * 40
TEXT = "# A studio\n" + START + "\n" + END + "\n"
ROWS = [PROJECT, PROFILE]


class ProfileTests(TestCase):
    def setUp(self):
        self.reader = Mock()
        self.writer = Mock()
        self.client = Mock()
        self.write = Mock()
        self.reader.access.return_value = nullcontext(self.client)
        self.writer.access.return_value = nullcontext(self.write)
        self.client.pages.return_value = ROWS
        self.client.get.side_effect = self.read
        self.files = Mock(return_value={"README.md": TEXT})
        self.files_patch = patch("refresh.profile_files", self.files)
        self.files_patch.start()
        self.addCleanup(self.files_patch.stop)
        self.message = "Initial profile"

    def read(self, path, query):
        if path == "/repos/example/.github/commits":
            return [{"sha": BASE, "commit": {"message": self.message}}]
        self.assertEqual(path, "/repos/example/alpha/commits")
        return [{"sha": "3" * 40, "commit": {"committer": {"date": PROJECT["pushed_at"]}}}]

    def run_refresh(self, *, writer=True, scheduled=False):
        return refresh(TARGET, self.reader, self.writer if writer else None,
                       CUTOFF, scheduled=scheduled)

    def test_preview_never_requests_a_writer(self):
        self.assertEqual(self.run_refresh(writer=False), "would-change")
        self.writer.access.assert_not_called()
        self.client.request.assert_not_called()

    def test_empty_profile_and_no_markers(self):
        for files in ({}, {"README.md": "A custom profile"}):
            self.files.return_value = files
            self.assertEqual(self.run_refresh(), "waiting")
        self.client.pages.return_value = [PROJECT]
        self.assertEqual(self.run_refresh(), "waiting")
        self.writer.access.assert_not_called()

    def test_one_conditional_commit_then_noop(self):
        def mutate(method, path, payload):
            self.assertEqual((method, path), ("POST", "/graphql"))
            data = payload["variables"]["input"]
            self.assertEqual(data["expectedHeadOid"], BASE)
            self.assertEqual(data["branch"], {"repositoryNameWithOwner": "example/.github",
                                              "branchName": "main"})
            change, = data["fileChanges"]["additions"]
            self.assertEqual(change["path"], "profile/README.md")
            md = base64.b64decode(change["contents"]).decode()
            self.assertIn("1 commit", md)
            self.assertNotIn("alpha", md)
            self.files.return_value = {"README.md": md}
            self.message = data["message"]["body"]
            return {"data": {"createCommitOnBranch": {"commit": {"oid": AFTER}}}}

        self.write.request.side_effect = mutate
        self.assertEqual(self.run_refresh(), "published")
        self.writer.access.assert_called_once_with("example", 42, write_repo=300)
        self.assertEqual(self.run_refresh(), "unchanged")
        self.client.get.reset_mock()
        self.assertEqual(self.run_refresh(scheduled=True), "unchanged")
        self.assertEqual(self.client.get.call_count, 1)
        self.assertEqual(self.write.request.call_count, 1)

    def test_branch_conflict_never_retried(self):
        self.write.request.return_value = {"errors": [{"message": "head changed"}]}
        with self.assertRaises(ValueError):
            self.run_refresh()
        self.assertEqual(self.write.request.call_count, 1)

    def test_invalid_paths_incomplete_reads_and_missing_projects(self):
        with self.assertRaises(ValueError):
            publish(self.write, TARGET, PROFILE, BASE,
                    {"README.md": TEXT, "../config": "bad"}, CUTOFF, None)
        self.write.request.assert_not_called()
        self.client.get.side_effect = ApiError(403)
        with self.assertRaises(ApiError):
            self.run_refresh()
        self.client.get.side_effect = self.read
        with self.assertRaises(ValueError):
            refresh(Target("example", 42, minimum=2), self.reader, self.writer, CUTOFF)
        self.writer.access.assert_not_called()

    def test_different_owner_and_duplicate_inventory(self):
        for rows in ([dict(PROFILE, owner=dict(ORG, id=17))], ROWS + ROWS, [dict(PROFILE, visibility="private")]):
            self.client.pages.return_value = rows
            with self.assertRaises(ValueError):
                inventory(self.client, TARGET)

    def test_symlink_refused(self):
        self.client.get.side_effect = None
        self.client.get.return_value = {"truncated": False, "tree": [
            {"path": "profile/README.md", "mode": "120000", "type": "blob"}]}
        with self.assertRaises(ValueError):
            profile_files(self.client, "/repos/example/.github", BASE, ["README.md"])

    def test_fast_path_excludes_profile_and_expires(self):
        hint = snapshot(TARGET, ROWS, CUTOFF)
        self.assertTrue(hint)
        self.assertEqual(hint, snapshot(TARGET, [PROJECT], CUTOFF))
        self.assertNotEqual(hint, snapshot(TARGET, ROWS, "2026-03-01"))
        for change in ({"pushed_at": None}, {"default_branch": "changed"}, {"visibility": "public"}):
            self.assertNotEqual(hint, snapshot(TARGET, [dict(PROJECT, **change)], CUTOFF))

    def test_reject_malformed_configuration(self):
        valid = {"org": "example", "id": 42}
        self.assertEqual(configure(json.dumps([valid])), [TARGET])
        for entries in ([], [valid, valid], [dict(valid, org="../test")],
                        [dict(valid, layout="waves")], [dict(valid, enabled="true")]):
            with self.assertRaises(ValueError):
                configure(json.dumps(entries))

    def test_no_private_values_in_output(self):
        config = json.dumps([{"org": "example", "id": 42}])
        data = {"PROFILE_TARGETS": config, "READER_CLIENT_ID": "client", "READER_PRIVATE_KEY": "demo"}
        out = StringIO()
        with patch.dict(os.environ, data, clear=True), redirect_stdout(out):
            with patch("refresh.refresh", side_effect=RuntimeError("example/alpha secret")) as action:
                self.assertEqual(main(["--publish"]), 1)
                action.assert_not_called()
                os.environ.update(data)
                self.assertEqual(main([]), 1)
                action.assert_called_once()
        self.assertNotIn("example", out.getvalue())
        self.assertNotIn("secret", out.getvalue())


class AppTests(TestCase):
    def test_short_lived_app_signature_with_generated_disposable_key(self):
        key = subprocess.run(["/usr/bin/openssl", "genrsa", "2048"], check=True,
                             capture_output=True).stdout.decode()
        token = app_jwt("demo", key)
        header, payload, signature = token.split(".")
        self.assertEqual(json.loads(base64.urlsafe_b64decode(header + "=="))["alg"], "RS256")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
        self.assertEqual(claims["iss"], "demo")
        self.assertEqual(claims["exp"] - claims["iat"], 540)
        self.assertTrue(signature)

    def test_inventory_truncation(self):
        client = GitHub("dummy")
        client.get = Mock(return_value={"total_count": 9, "repositories": [PROJECT]})
        with self.assertRaises(ValueError):
            list(client.pages("/installation/repositories", key="repositories"))

    @patch("github_api.app_jwt", return_value="demo")
    @patch("github_api.GitHub")
    def test_writer_scope_and_revocation(self, api, _jwt):
        app, session = Mock(), Mock()
        api.side_effect = [app, session]
        perms = {"contents": "write", "metadata": "read"}
        app.get.return_value = dict(account=ORG, id=10, permissions=perms, repository_selection="selected")
        app.request.return_value = {"token": "temporary", "permissions": perms}
        session.pages.return_value = [PROFILE]
        with App("client", "key").access("example", 42, write_repo=300) as writer:
            self.assertIs(writer, session)
        app.request.assert_called_once_with("POST", "/app/installations/10/access_tokens",
                                            {"permissions": {"contents": "write"}, "repository_ids": [300]})
        session.request.assert_called_once_with("DELETE", "/installation/token")

    @patch("github_api.app_jwt", return_value="demo")
    @patch("github_api.GitHub")
    def test_excess_permissions_blocked(self, api, _jwt):
        app = api.return_value
        app.get.return_value = dict(account=ORG, id=10, permissions={"contents": "write"},
                                    repository_selection="all")
        for repo in (None, 300):
            with self.assertRaises(ValueError):
                with App("client", "key").access("example", 42, write_repo=repo):
                    self.fail("Issued an overprivileged token")
        app.request.assert_not_called()
