"""Runs real C++ programs in the real container. Needs Docker and the image, but no database.

    python -m pytest visualizer/tests
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

for folder in ("backend", "runner"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / folder))

import sandbox  # noqa: E402
from app.services.recording import Recording  # noqa: E402
from sandbox import SandboxError, TooLarge  # noqa: E402

START = "#include <bits/stdc++.h>\n#include <unistd.h>\nusing namespace std;\n"


def run_code(code, program_input=""):
    """Run it as the server does: the runner starts the container, the backend checks the answer."""
    return Recording.model_validate_json(sandbox.run_code(code, program_input))


def run_main(body, program_input="", before=""):
    """The body starts at line 5, if nothing comes before main."""
    recording = run_code(f"{START}{before}int main() {{\n{body}\n}}\n", program_input)
    return recording.model_dump()


def values(step):
    """name -> text, or a list for arrays."""
    return {v["name"]: plain(v["value"]) for v in step["variables"]}


def plain(value):
    return value if isinstance(value, str) else [plain(item) for item in value["items"]]


def labels(result):
    """["main()", "fib(2) = 1"]"""
    return [
        f"{c['function']}({', '.join(c['arguments'])})" + (f" = {c['result']}" if c["result"] else "")
        for c in result["calls"]
    ]


# --- What is recorded ---


def test_lines_variables_and_output():
    result = run_main('int n;\ncin >> n;\nn *= 2;\ncout << n << "\\n";\ncout << "é!";', "21")
    assert (result["status"], result["output"]) == ("finished", "42\né!")
    steps = {step["line"]: step for step in result["steps"]}
    assert result["calls"][steps[7]["call"]]["function"] == "main"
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
    assert (len(found["wide"]), len(found["wide"][0])) == (21, 20)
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
    inside = [s for s in result["steps"] if s["call"] > 0]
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
    assert labels(result) == ["main()"]
    assert values(result["steps"][-1])["v"] == ["1", "2", "3"]


# --- Function calls ---


def test_recursion_with_callers_and_results():
    before = "int fib(int n) {\nif (n < 2) return n;\nreturn fib(n - 1) + fib(n - 2);\n}\n"
    result = run_main("int x = fib(3);\nreturn 0;", before=before)
    assert labels(result) == [
        "main()", "fib(3) = 2", "fib(2) = 1", "fib(1) = 1", "fib(0) = 0", "fib(1) = 1",
    ]  # fmt: skip
    assert [c["caller"] for c in result["calls"]] == [None, 0, 1, 2, 2, 1]
    # Every call has its own n, also when the function continues after an inner call.
    first = [values(s)["n"] for s in result["steps"] if s["call"] == 1]
    assert len(first) >= 3 and set(first) == {"3"}


def test_the_way_back_is_recorded():
    before = "void go(int n) {\nif (n > 0) {\ngo(n - 1);\n}\n}\n"
    result = run_main("go(2);\nint x = 1;\nreturn x;", before=before)
    seen = [(s["call"], s["line"]) for s in result["steps"]]
    assert seen[-6:] == [(3, 8), (2, 8), (1, 8), (0, 11), (0, 12), (0, 13)]


def test_functions_on_one_line_and_other_results():
    before = """int down(int n) { return n < 1 ? 7 : down(n - 1); }
bool even(long long n) { return n % 2 == 0; }
double half(const double &x) { return x / 2; }
string name(string s, char c) { return s + c; }
void nothing() {}
struct P { int x; int get(int y) { return x + y; } };
template <class T> T same(T x) { return x; }
"""
    result = run_main(
        "down(2);\neven(4);\nhalf(3);\nname(\"a\", 'b');\nnothing();\nP p{4};\np.get(1);\nsame(5);",
        before=before,
    )
    assert labels(result) == [
        "main()", "down(2) = 7", "down(1) = 7", "down(0) = 7", "even(4) = true", "half(3) = 1.5",
        "name(s, 98 'b')", "nothing()", "P::get(1) = 5", "same<int>(5) = 5",
    ]  # fmt: skip


def test_arrays_as_arguments():
    before = """int g[4] = {1, 2, 3, 4};
void change(int a[], int n) {
a[0] = n;
if (n > 0) change(a + 1, n - 1);
}
int corner(int t[][3], const int *p, char *s, int *unknown) {
return t[1][2];
}
"""
    body = "int n = 3;\nint a[n] = {};\nint t[2][3] = {{1, 2, 3}, {4, 5, 6}};\nchar s[5] = \"hey\";" \
           "\nchange(a, 2);\nchange(g, 0);\ncorner(t, g, s, new int[2]);"
    result = run_main(body, before=before)
    assert labels(result)[1:4] == ["change(a, 2)", "change(a, 1)", "change(a, 0)"]
    last = {s["call"]: values(s) for s in result["steps"]}
    assert (last[1]["a"], last[2]["a"], last[3]["a"]) == (["2", "1", "0"], ["1", "0"], ["0"])
    assert last[4]["a"] == ["0", "2", "3", "4"]
    assert (last[5]["t"], last[5]["p"]) == ([["1", "2", "3"], ["4", "5", "6"]], ["0", "2", "3", "4"])
    assert '"hey"' in last[5]["s"]
    assert last[5]["unknown"].startswith("0x")  # nobody knows its length


def test_recursive_lambdas():
    body = """function<int(int)> fact = [&](int n) {
if (n == 0) return 1;
return n * fact(n - 1);
};
int x = fact(2);
auto dfs = [&](auto &&self, int n) -> int {
if (n == 0) return 0;
return self(self, n - 1) + 1;
};
x = dfs(dfs, 1);
function<bool(int, int)> larger = [](int a, int b) { return a > b; };
vector<int> v = {1, 2, 3};
sort(v.begin(), v.end(), [](int a, int b) { return a > b; });
return 0;"""
    result = run_main(body)
    assert result["status"] == "finished"
    assert labels(result) == [
        "main()", "fact(2) = 2", "fact(1) = 1", "fact(0) = 1", "dfs(self, 1) = 1", "dfs(self, 0) = 0",
    ]  # fmt: skip
    assert [c["caller"] for c in result["calls"]] == [None, 0, 1, 2, 0, 4]
    assert values(result["steps"][-1])["v"] == ["3", "2", "1"]


def test_exceptions_end_several_calls():
    before = "void fall(int n) {\nif (n == 0) throw 5;\nfall(n - 1);\n}\nint one() {\nreturn 1;\n}\n"
    body = "int x = 0;\ntry {\nfall(2);\n} catch (int e) {\nx = e;\n}\nx += one();\nreturn 0;"
    result = run_main(body, before=before)
    assert labels(result) == ["main()", "fall(2)", "fall(1)", "fall(0)", "one() = 1"]
    assert result["calls"][4]["caller"] == 0
    assert values(result["steps"][-1])["x"] == "6"


def test_very_deep_recursion():
    before = "int deep(int n) {\nint x = n;\nreturn deep(n + 1) + x;\n}\n"
    result = run_main("deep(0);", before=before)
    # At every step, GDB walks through all open calls. On a slow computer, the time ends first.
    assert result["status"] in ("step_limit", "time_limit"), result["message"]
    assert len(result["calls"]) > 200


# --- Linked lists and trees ---


def nodes_at_end(result):
    """number -> {field: text}. Every step has only the new and changed nodes."""
    nodes = {}
    for step in result["steps"]:
        for node in step["nodes"]:
            nodes[node["number"]] = {f["name"]: f["value"] for f in node["fields"]}
    return nodes


def test_a_tree_is_built_by_recursion():
    before = """struct Node { int key; Node *left = nullptr, *right = nullptr; Node(int k) : key(k) {} };
Node *insert(Node *node, int key) {
if (!node) return new Node(key);
if (key < node->key) node->left = insert(node->left, key);
else node->right = insert(node->right, key);
return node;
}
"""
    result = run_main("Node *root = insert(nullptr, 5);\ninsert(root, 3);\nreturn 0;", before=before)
    # The constructor is not a call that anybody wants to see.
    assert labels(result) == [
        "main()", "insert(nullptr, 5) = #1", "insert(#1, 3) = #1", "insert(nullptr, 3) = #2",
    ]  # fmt: skip
    assert nodes_at_end(result) == {
        1: {"key": "5", "left": "#2", "right": "nullptr"},
        2: {"key": "3", "left": "nullptr", "right": "nullptr"},
    }
    assert values(result["steps"][-1])["root"] == "#1"
    assert sum(len(s["nodes"]) for s in result["steps"]) <= 4  # not repeated at every step


def test_nodes_in_many_forms():
    before = """struct ListNode { int val; ListNode *next; };
struct Trie {
Trie *next[26] = {};
bool end = false;
};
struct Smart { string s; unique_ptr<Smart> next; };
struct Graph { int id; vector<Graph *> to; };
struct Plain { int x; };
struct List { ListNode *head = nullptr; int size = 0;
void push(int v) {
head = new ListNode{v, head};
size++;
}
};
"""
    result = run_main(
        """ListNode dummy{0, nullptr};
ListNode *tail = &dummy;
tail->next = new ListNode{1, nullptr};
List list;
list.push(4);
Trie *t = new Trie();
t->next[2] = new Trie();
auto u = make_unique<Smart>();
u->s = "hi";
u->next = make_unique<Smart>();
Graph a{1}, b{2};
a.to = {&b, &a};
Plain *p = new Plain{7};
queue<ListNode *> q;
q.push(tail);
return 0;""",
        before=before,
    )
    assert result["status"] == "finished", result["message"]
    found = values(result["steps"][-1])
    nodes = nodes_at_end(result)
    at = lambda text: nodes[int(text[1:])]  # noqa: E731
    assert found["dummy"] == found["tail"] and at(at(found["tail"])["next"])["val"] == "1"
    assert found["list"].startswith("{head = #") and found["list"].endswith(", size = 1}")
    assert at(at(found["t"])["next['c']"]) == {"end": "false"}
    assert at(found["u"])["s"] == '"hi"' and at(at(found["u"])["next"])["next"] == "nullptr"
    assert at(found["a"]) == {"id": "1", "to[0]": found["b"], "to[1]": found["a"]}
    assert found["p"] == "→ {x = 7}"
    assert found["q"] == [found["tail"]]


def test_wrong_pointers_and_many_nodes():
    before = "struct Node { int v; Node *next; };\n"
    result = run_main(
        "Node *wrong = (Node *)12345;\nNode *head = nullptr;\nfor (int i = 0; i < 60; i++) {\n"
        "head = new Node{i, head};\n}\nreturn 0;",
        before=before,
    )
    assert result["status"] == "finished"
    nodes = nodes_at_end(result)
    assert nodes[int(values(result["steps"][-1])["wrong"][1:])] == {}
    assert max(len(s["nodes"]) for s in result["steps"]) <= 50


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
    # Everything until the problem is kept. One exception: in gVisor, too much memory can end the whole
    # container, and the recording with it.
    lost = status == "memory_limit" and os.environ.get("SANDBOX_RUNTIME") == "runsc"
    if status not in ("compile_error", "finished") and not lost:
        assert result["steps"]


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
    if result["status"] == "tracer_error":  # gVisor: the whole container was stopped
        assert "too many processes" in result["message"]
    else:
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
    with pytest.raises(ValidationError):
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


# --- Graphs ---


def test_global_arrays_of_a_graph():
    result = run_main(
        """int u = 1, v = 20;
adj[u].push_back(v);
visited[u] = true;
strcpy(text, "abc");
return 0;""",
        before="vector<int> adj[200005]; bool visited[200005]; char text[200005];\n",
    )
    last = values(result["steps"][-1])
    assert len(last["adj"]) == 21  # nodes 1 to 20
    assert last["adj"][:3] == [[], ["20"], []]
    assert last["visited"][:3] == ["false", "true", "false"]
    assert last["text"] == '"abc"'


def test_a_lambda_knows_only_the_variables_it_uses():
    result = run_main(
        """int n = 3, other = 4;
vector<vector<pair<int, int>>> adj(n);
adj[0].push_back({2, 7});
function<int(int)> dfs = [&](int u) {
int sum = 0;
for (auto [v, w] : adj[u]) {
sum += w + dfs(v);
}
return sum;
};
auto twice = [&](int x) { return x * n; };
return dfs(0) - 7 + twice(0);"""
    )
    first_dfs = next(i for i, c in enumerate(result["calls"]) if c["function"] == "dfs")
    inside = [step for step in result["steps"] if step["call"] == first_dfs]
    names = {name for step in inside for name in values(step)}
    assert names == {"u", "sum", "v", "w", "adj", "dfs"}
    assert values(inside[-1])["adj"] == [["{first = 2, second = 7}"], [], []]
    assert values(inside[-1])["dfs"] == "a function"
    assert values(result["steps"][-1])["twice"] == "a function"


def test_the_fields_of_a_class_are_variables_in_its_functions():
    result = run_main(
        "Dsu dsu(3);\ndsu.unite(0, 1);\ndsu.reset(9);",
        before="""struct Dsu { vector<int> parent; int parts;
Dsu(int n) : parent(n), parts(n) { iota(parent.begin(), parent.end(), 0); }
void unite(int a, int b) {
parent[b] = a;
parts--;
}
void reset(int parts) {
this->parts = parts;
} };
""",
    )
    unite = next(i for i, c in enumerate(result["calls"]) if c["function"] == "Dsu::unite")
    last = [step for step in result["steps"] if step["call"] == unite][-1]
    assert values(last) == {"a": "0", "b": "1", "parent": ["0", "0", "2"], "parts": "2"}
    reset = next(s for s in result["steps"] if s["call"] == unite + 1)
    assert values(reset)["parts"] == "9"  # the parameter hides the field


# --- Whole programs ---

ROOT = Path(__file__).resolve().parents[2]
# file -> (input, output). endless.cpp is left out: test_every_way_to_end has a program like it.
EXAMPLES = {
    "sorting.cpp": ("3  3 1 2", "swaps: 2"),
    "binary_search.cpp": ("8  1 3 4 7 9 11 15 20  11", "Position 5"),
    "grid.cpp": ("", "10"),
    "paths.cpp": ("", "4"),
    "fibonacci.cpp": ("", "3"),
    "merge_sort.cpp": ("", "1 2 3 4 5 6"),
    "linked_list.cpp": ("", "4 3 2 1"),
    "search_tree.cpp": ("", "3 4 5 8 9"),
    "graph_dfs.cpp": ("6 5  1 2  1 3  2 4  3 4  4 5", "2"),
    "dijkstra.cpp": ("5 6  0 1 4  0 2 1  2 1 2  1 3 5  2 3 8  3 4 3", "0 3 1 8 11"),
}


@pytest.mark.parametrize("name", EXAMPLES)
def test_examples(name):
    program_input, output = EXAMPLES[name]
    recording = run_code((ROOT / "visualizer/examples" / name).read_text(), program_input)
    assert recording.status == "finished", recording.message
    assert recording.output.strip() == output


def test_every_example_is_tested():
    files = {path.name for path in (ROOT / "visualizer/examples").glob("*.cpp")}
    assert files == EXAMPLES.keys() | {"endless.cpp"}


def test_the_real_recording_of_the_page_tests_is_up_to_date():
    """`npm test` draws this recording. If this fails, the recorder and the page may not fit together.

    After a wanted change: python visualizer/tests/test_visualizer.py
    """
    assert json.loads((REAL / "recording.json").read_text()) == record_real_program()


REAL = ROOT / "frontend/tests/real"


def record_real_program():
    return run_code((REAL / "program.cpp").read_text()).model_dump()


if __name__ == "__main__":
    (REAL / "recording.json").write_text(json.dumps(record_real_program(), indent=1) + "\n")
