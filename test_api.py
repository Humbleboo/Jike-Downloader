from unittest import TestCase
from unittest.mock import Mock
from quark_api import call, choose, files, InvalidDownload, MiB


class QuarkTests(TestCase):
    def test_pages(self):
        ctx = Mock()
        resp = ctx.request.fetch.return_value
        resp.status = 200
        resp.json.side_effect = [
            {"data":{"list":[{"fid":i} for i in range(n)]}, "metadata":{"_total":101}}
            for n in (100,1)]
        self.assertEqual(len(list(files(ctx, {}))), 101)
        self.assertEqual(ctx.request.fetch.call_args.kwargs["params"]["_page"], 2)
        self.assertEqual(resp.dispose.call_count, 2)

    def test_rejection(self):
        ctx = Mock()
        resp = ctx.request.fetch.return_value
        resp.status = 200
        resp.json.return_value = {"code":23018, "message":"private"}
        with self.assertRaisesRegex(InvalidDownload,"^download API code 23018$"):
            call(ctx, {}, "download", method="POST", data={"fids":["test"]})
        resp.dispose.assert_called_once()

    def test_empty(self):
        with self.assertRaises(InvalidDownload):
            choose([{"size": 0}])

    def test_long_errors(self):
        from unittest.mock import patch
        from requests.exceptions import ReadTimeout
        from bench import benchmark
        with patch("bench.sample", side_effect=[(40*MiB,None)]+[ReadTimeout()]*18):
            result = benchmark("unused", {}, long_run=True)
        self.assertEqual([f["connections"] for f in result["failures"]], [1,8,8,1])
        self.assertEqual(result["summary"], {})
