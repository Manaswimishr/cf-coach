// Linked into every program. C++ collects output and writes it later when it does not go to a
// screen. This switches that off, so the page can show the output at the line that printed it.
#include <cstdio>
#include <iostream>

namespace {
struct Setup {
    Setup() {
        std::setvbuf(stdout, nullptr, _IONBF, 0);  // printf
        std::cout << std::unitbuf;                 // cout, also after sync_with_stdio(false)
    }
} setup;
}  // namespace
