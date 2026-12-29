"""Runs real C++ programs in the real container. Needs Docker and the image, but no database.

    python -m pytest visualizer/tests
"""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services import sandbox  # noqa: E402
from app.services.sandbox import SandboxError, TooLarge, run_code  # noqa: E402

START = "#include <bits/stdc++.h>\n#include <unistd.h>\nusing namespace std;\n"


def run_main(body, program_input="", before=""):
    """The body starts at line 5, if nothing comes before main."""
    recording = run_code(f"{START}{before}int main() {{\n{body}\n}}\n", program_input)
    return recording.model_dump()


def values(step):
    """name -> text, or a list for arrays."""
    return {v["name"]: plain(v["value"]) for v in step["variables"]}


def plain(value):
    return value if isinstance(value, str) else [plain(item) for item in value["items"]]


# --- What is recorded ---


def test_lines_variables_and_output():
    result = run_main('int n;\ncin >> n;\nn *= 2;\ncout << n << "\\n";\ncout << "é!";', "21")
    assert (result["status"], result["output"]) == ("finished", "42\né!")
    steps = {step["line"]: step for step in result["steps"]}
    assert steps[7]["function"] == "main"
    assert values(steps[7]) == {"n": "21"}  # line 7 has not run yet
    assert values(steps[8]) == {"n": "42"}
    assert [steps[n]["output_length"] for n in (8, 9, 10)] == [0, 3, 5]


def test_output_appears_at_its_line_with_fast_io():
    result = run_main('ios::sync_with_stdio(false);\ncin.tie(nullptr);\ncout << "a";\nint x = 1;')
    assert result["steps"][-1]["output_length"] == 1


def test_arrays_vectors_and_other_types():
    result = run_main(
        """int a[3] = {1, 2, 3};
vector<string> words = {"hi", "yo"};
vector<vector<int>> grid(2, vector<int>(3, 7));
array<int, 2> pair_of = {4, 5};
deque<int> d = {8, 9};
vector<bool> flags = {true, false};
map<int, int> m = {{1, 2}};
char name[10] = "bob";
vector<int> empty_one;
vector<int> big(5000, 1);
int wide[30][40] = {};
int cube[2][2][2] = {};
auto &ref = a;
return 0;"""
    )
    found = values(result["steps"][-1])
    assert found["a"] == found["ref"] == ["1", "2", "3"]
    assert found["words"] == ['"hi"', '"yo"']
    assert found["grid"] == [["7"] * 3] * 2
    assert (found["pair_of"], found["d"], found["flags"]) == (["4", "5"], ["8", "9"], ["true", "false"])
    assert "[1] = 2" in found["m"]
    assert found["name"] == '"bob"'
    assert found["empty_one"] == []
    big = next(v["value"] for v in result["steps"][-1]["variables"] if v["name"] == "big")
    assert (big["length"], len(big["items"])) == (5000, 100)
    assert (len(found["wide"]), len(found["wide"][0])) == (20, 20)
    assert found["cube"][0][0] == "{0, 0}"


def test_variables_are_hidden_until_they_are_set():
    body = "for (int i = 0; i < 2; i++) {\nint x = 5;\n}\nfor (int i = 7; i < 8; i++) {\nint y = 6;\n}"
    seen = [(s["line"], values(s)) for s in run_main(body)["steps"]]
    for expected in [(5, {}), (6, {"i": "0"}), (5, {"i": "0"}), (6, {"i": "1"}), (8, {}), (9, {"i": "7"})]:
        assert expected in seen
    assert all(v.get("i") in (None, "0", "1", "7") for _, v in seen)
    assert all(v.get("x") in (None, "5") for _, v in seen)


def test_functions_and_global_variables():
    before = "int calls = 0;\nint half(int n) {\nint result = n / 2;\ncalls++;\nreturn result;\n}\n"
    result = run_main("int a = half(8) + half(6);\nreturn 0;", before=before)
    inside = [s for s in result["steps"] if s["function"].startswith("half")]
    assert [values(s)["n"] for s in inside if s["line"] == 6] == ["8", "6"]
    # The second call must not show the result of the first one.
    assert all("result" not in values(s) for s in inside if s["line"] == 6)
    last = result["steps"][-1]
    assert values(last) == {"a": "7", "calls": "2"}
    assert {v["name"]: v["scope"] for v in last["variables"]} == {"a": "local", "calls": "global"}


def test_the_standard_library_is_stepped_over():
    before = "bool larger(int a, int b) { return a > b; }\n"
    result = run_main(
        "vector<int> v = {1, 3, 2};\nsort(v.begin(), v.end(), larger);\n"
        "sort(v.begin(), v.end(), [](int a, int b) { return a < b; });\nreturn 0;",
        before=before,
    )
    assert result["status"] == "finished"
    assert {s["function"] for s in result["steps"]} == {"main"}
    assert values(result["steps"][-1])["v"] == ["1", "2", "3"]


# --- How it can end ---


@pytest.mark.parametrize(("body", "status", "message"), [
    ("int x = \"text\";", "compile_error", "main.cpp:5"),
    ("int *p = nullptr;\n*p = 1;", "crashed", "at line 6 (SIGSEGV)"),
    ("int zero = 0;\ncout << 10 / zero;", "crashed", "at line 6 (SIGFPE)"),
    ("vector<int> v;\nv.at(3) = 1;", "crashed", "at line 6 (SIGABRT)"),
    ("return 3;", "finished", "exit code 3"),
    ("int x = 0;\nfor (int i = 0; i >= 0; i++) {\nx++;\n}", "step_limit", "1,000 steps"),
    ("volatile int x = 0;\nwhile (true) x++;", "time_limit", "last line was 6"),
    ("int i = 0;\nwhile (i < 200) {\nmemset(malloc(10 << 20), 1, 10 << 20);\ni++;\n}",
     "memory_limit", "memory"),
    ('while (true)\ncout << string(5000, \'a\') << "\\n";', "output_limit", "64 KB"),
    ("vector<string> v(100, string(180, 'a')), w = v;\nfor (int i = 0; i < 5000; i++)\nv[0][0] = 'b';",
     "trace_limit", "too large"),
])  # fmt: skip
def test_every_way_to_end(body, status, message):
    result = run_main(body)
    assert result["status"] == status, result["message"]
    assert message in result["message"]
    if status not in ("compile_error", "finished"):
        assert result["steps"]  # everything until the problem is kept


def test_other_compiler_problems():
    assert run_code("int x;").status == "compile_error"  # no main
    assert run_code("").status == "compile_error"


def test_large_global_arrays_are_not_too_slow():
    before = "int dp[2000][2000]; long long sums[200005]; vector<int> graph[1005];\n"
    result = run_main("for (int i = 0; i < 5000; i++) {\ndp[i % 9][1]++;\n}", before=before)
    assert len(result["steps"]) >= 400, result["message"]


# --- Hostile programs ---


def test_no_network_no_disk_no_rights():
    result = run_main(
        """cout << system("cat /proc/net/route | tail -n +2 | wc -l");
cout << (fopen("/etc/x", "w") == nullptr) << (fopen("/opt/visualizer/x", "w") == nullptr) << endl;
system("grep CapEff /proc/self/status; id -u; env; ls /var/run/docker.sock");
return 0;"""
    )
    output = result["output"]
    assert output.startswith("0\n0" + "11\n")
    assert "CapEff:\t0000000000000000" in output
    assert "\n10001\n" in output
    assert "PASSWORD" not in output and "SECRET" not in output
    assert "No such file" in output


def test_endless_processes_are_stopped():
    result = run_main(
        'int n = 0;\nfor (int i = 0; i < 300; i++) {\npid_t p = fork();\n'
        'if (p == 0) { sleep(20); _exit(0); }\nif (p < 0) break;\nn++;\n}\ncout << n << endl;'
    )
    assert result["status"] == "finished"
    assert int(result["output"].split()[-1]) < 64


def test_a_program_that_attacks_the_recording_only_hurts_itself(monkeypatch):
    monkeypatch.setattr(sandbox, "uuid", FixedName)
    # It floods the answer of the container directly.
    flood = 'FILE* f = fopen("/proc/1/fd/1", "w");\nstring s(1 << 20, \'x\');\n' \
            'for (int i = 0; i < 100; i++)\nfwrite(s.data(), 1, s.size(), f);'
    with pytest.raises(SandboxError):
        run_main(flood)
    # It kills GDB.
    result = run_main('system("pkill gdb; kill -9 $(ls /proc | grep -E ^[0-9]+$ | grep -vx 1)");')
    assert result["status"] in ("tracer_error", "memory_limit", "finished", "crashed")
    assert not container_exists(f"cf-coach-run-test-{os.getpid()}")


def test_an_invented_recording_is_refused():
    # This program answers in the place of our script and ends the container.
    invented = '{\\"status\\": \\"finished\\", \\"steps\\": \\"many\\"}'
    body = f'FILE* f = fopen("/proc/1/fd/1", "w");\nfputs("{invented}", f);\nfclose(f);'
    with pytest.raises(SandboxError, match="not a recording"):
        run_main(body)


def test_the_outer_time_limit(monkeypatch):
    monkeypatch.setattr(sandbox, "uuid", FixedName)
    monkeypatch.setattr(sandbox, "WHOLE_RUN_SECONDS", 3)
    result = run_main("while (true);")
    assert result["status"] == "time_limit"
    assert not container_exists(f"cf-coach-run-test-{os.getpid()}")


class FixedName:
    """Instead of uuid, so that the test knows the name of its container."""

    @staticmethod
    def uuid4():
        return SimpleNamespace(hex=f"test-{os.getpid()}")


def container_exists(name):
    names = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True, check=True
    )
    return name in names.stdout.split()


# --- Problems that are not the fault of the code ---


def test_missing_image_and_too_much_code(monkeypatch):
    with pytest.raises(TooLarge):
        run_code("x" * 70_000)
    monkeypatch.setattr(sandbox, "IMAGE", "cf-coach-does-not-exist")
    with pytest.raises(SandboxError, match="Build it first"):
        run_code("int main() {}")


def test_docker_is_not_running(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")
    with pytest.raises(SandboxError, match="Is Docker running"):
        run_code("int main() {}")
