"""Synthetic REST pages only. No access token or network required."""

from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from collector import NoHistory, collect


def project(name="alpha", visibility="private"):
    return dict(name=name, visibility=visibility, full_name=f"demo/{name}",
                owner={"login": "demo"}, default_branch="release/next")


def commit(number=1, stamp="2025-07-15T03:59:00Z"):
    return dict(sha=f"{number:040x}", commit=dict(
        committer={"date": stamp}, tree={"sha": f"{number + 1000:040x}"},
        message="This message must stay out of profile data",
    ))


def file(name, number=1, size=60, mode="100644"):
    return dict(type="blob", mode=mode, size=size, path=name, sha=f"{number:040x}")


class CollectionTests(TestCase):
    def test_cutoff_distinct_commits_and_active_repositories(self):
        api = Mock()
        shared = commit(1, "2025-07-15T04:59:59Z")
        later = commit(2, "2025-07-15T05:00:00Z")
        winter = commit(3, "2025-01-01T05:59:59Z")
        api.get.side_effect = [[later, shared], [shared], [winter], [later]]
        repos = [project(".github"), project(".github-private"), project(),
                 project("beta", "public"), project("gamma", "internal"), project("new")]
        self.assertEqual(collect(api, repos, "standard", date(2025, 7, 14)), {
            "as_of": "2025-07-14", "repos": 3, "private": 2, "public": 1,
            "month_repos": 2, "year_repos": 2, "merged": 0, "sources": {},
            "languages": {}, "days": {"2025-07-14": 1, "2024-12-31": 1},
        })
        self.assertEqual(api.get.call_count, 4)
        api.pages.assert_not_called()

    def test_later_pages_use_original_tip_even_when_tip_is_after_cutoff(self):
        api = Mock()
        first = [commit(101, "2025-07-16T14:00:00Z")] + [commit(i) for i in range(99)]
        api.get.side_effect = [first, [commit(99)]]
        stats = collect(api, [project()], "waves", "2025-07-14")
        self.assertEqual(stats["days"], {"2025-07-14": 100})
        self.assertEqual(api.get.call_args_list[0].kwargs["query"],
                         {"page": 1, "per_page": 100, "sha": "release/next"})
        self.assertEqual(api.get.call_args_list[1].kwargs["query"],
                         {"page": 2, "per_page": 100, "sha": first[0]["sha"]})
        api.get.side_effect = [first, [first[-1]]]
        with self.assertRaises(ValueError):
            collect(api, [project()], "waves", "2025-07-14")

    def test_source_paths_and_unique_blob_bytes_at_reporting_tip(self):
        api = Mock()
        earlier = commit()
        tree = dict(truncated=False, tree=[
            file("docs/intro.HTML"), file("duplicate.html"), file("bin/test.PY", 2, 12, "100755"),
            file("dist/pack.min.js"), file("src/vendor/demo.ts"), file("Node_Modules/file.js"),
            file("link.js", mode="120000"), file("blank.js", size=0), file("data.json"),
        ])
        for layout in ("studio", "ledger", "property"):
            api.get.side_effect = [
                [commit(2, "2025-07-16T15:00:00Z"), earlier], tree, [commit(3)], tree,
            ]
            stats = collect(api, [project(), project("beta")], layout, "2025-07-14")
            self.assertEqual(stats["sources"], {"HTML": 4, "Python": 2})
            self.assertEqual(stats["languages"], {"HTML": 60, "Python": 12})
            self.assertTrue(api.get.call_args_list[-3].args[0].endswith(earlier["commit"]["tree"]["sha"]))

    def test_merged_pulls_scoped_to_project_and_date(self):
        api = Mock()
        api.get.return_value = [commit()]
        merged = dict(number=1, merged_at="2025-07-15T04:00:00Z")
        api.pages.side_effect = [
            iter([merged, merged, dict(number=2, merged_at=None),
                  dict(number=3, merged_at="2025-07-15T05:00:00Z")]), iter([merged]),
        ]
        result = collect(api, [project(), project("beta")], "events", "2025-07-14")
        self.assertEqual(result["merged"], 2)
        self.assertEqual(api.pages.call_count, 2)

    def test_incomplete_activity_never_becomes_zero(self):
        api = Mock()
        api.get.side_effect = [[commit()], {"truncated": True, "tree": []}]
        with self.assertRaises(ValueError):
            collect(api, [project()], "ledger", "2025-07-14")
        api.get.side_effect = [[commit(stamp="2025-07-16T12:00:00Z")]]
        with self.assertRaises(NoHistory):
            collect(api, [project()], "standard", "2025-07-14")
        api.get.side_effect = [[commit(stamp="untrusted date")]]
        with self.assertRaisesRegex(ValueError, "^Invalid activity timestamp$"):
            collect(api, [project()], "standard", "2025-07-14")

    def test_only_explicitly_empty_repositories_are_skipped(self):
        class Error(Exception):
            def __init__(self, status, empty):
                self.status = status
                self.empty_repo = empty

        api = Mock()
        with patch("collector.ApiError", Error):
            api.get.side_effect = [Error(409, True), [commit()]]
            result = collect(api, [project(), project("beta")], "standard", "2025-07-14")
            self.assertEqual(result["repos"], 1)
            for error in [Error(409, False), Error(403, False), Error(404, False)]:
                api.get.side_effect = [[commit()], error]
                with self.assertRaises(Error):
                    collect(api, [project(), project("beta")], "standard", "2025-07-14")
