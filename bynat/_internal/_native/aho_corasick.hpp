#pragma once

#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <queue>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace nb = nanobind;

namespace bynat_native {

inline bool is_ascii_str(std::string_view s) {
    for (unsigned char c : s) {
        if ((c & 0x80) != 0) {
            return false;
        }
    }
    return true;
}

inline unsigned char ascii_lower(unsigned char c) {
    if (c >= 'A' && c <= 'Z') {
        return static_cast<unsigned char>(c + ('a' - 'A'));
    }
    return c;
}

inline bool is_ascii_word_byte(unsigned char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
}

inline bool is_ascii_space_byte(unsigned char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f';
}

struct AsciiAhoCorasick {
    struct Node {
        std::array<std::int32_t, 128> next{};
        std::int32_t fail = 0;
        std::int32_t out_head = -1;
        Node() { next.fill(-1); }
    };

    struct Output {
        std::size_t len = 0;
        std::int64_t priority = 0;
        std::int32_t prev = -1;
    };

    std::vector<Node> nodes;
    std::vector<Output> outputs;

    AsciiAhoCorasick() { nodes.emplace_back(); }

    void add_keyword(std::string_view kw, std::int64_t priority) {
        std::int32_t cur = 0;
        for (unsigned char raw : kw) {
            const unsigned char ch = ascii_lower(raw);
            std::int32_t nxt = nodes[cur].next[ch];
            if (nxt == -1) {
                nxt = static_cast<std::int32_t>(nodes.size());
                nodes[cur].next[ch] = nxt;
                nodes.emplace_back();
            }
            cur = nxt;
        }
        const std::int32_t out_idx = static_cast<std::int32_t>(outputs.size());
        outputs.push_back(Output{kw.size(), priority, nodes[cur].out_head});
        nodes[cur].out_head = out_idx;
    }

    void build() {
        std::queue<std::int32_t> q;
        for (std::size_t ch = 0; ch < 128; ++ch) {
            const std::int32_t nxt = nodes[0].next[ch];
            if (nxt != -1) {
                nodes[nxt].fail = 0;
                q.push(nxt);
            } else {
                nodes[0].next[ch] = 0;
            }
        }
        while (!q.empty()) {
            const std::int32_t u = q.front();
            q.pop();
            const std::int32_t f = nodes[u].fail;
            for (std::size_t ch = 0; ch < 128; ++ch) {
                const std::int32_t nxt = nodes[u].next[ch];
                if (nxt != -1) {
                    const std::int32_t target = nodes[f].next[ch];
                    nodes[nxt].fail = target;
                    if (nodes[nxt].out_head == -1) {
                        nodes[nxt].out_head = nodes[target].out_head;
                    } else {
                        std::int32_t tail = nodes[nxt].out_head;
                        while (outputs[tail].prev != -1) {
                            tail = outputs[tail].prev;
                        }
                        outputs[tail].prev = nodes[target].out_head;
                    }
                    q.push(nxt);
                } else {
                    nodes[u].next[ch] = nodes[f].next[ch];
                }
            }
        }
    }
};

inline bool build_automaton(AsciiAhoCorasick& ac, const std::vector<std::string>& keywords) {
    std::unordered_map<std::string, std::int64_t> seen;
    seen.reserve(keywords.size() * 2 + 1);
    for (std::size_t i = 0; i < keywords.size(); ++i) {
        const std::string& kw = keywords[i];
        if (!is_ascii_str(kw) || kw.empty()) {
            return false;
        }
        std::string lower;
        lower.resize(kw.size());
        for (std::size_t j = 0; j < kw.size(); ++j) {
            lower[j] = static_cast<char>(ascii_lower(static_cast<unsigned char>(kw[j])));
        }
        const auto [it, inserted] = seen.emplace(lower, static_cast<std::int64_t>(i));
        if (inserted) {
            ac.add_keyword(lower, static_cast<std::int64_t>(i));
        }
    }
    ac.build();
    return true;
}

inline nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>
first_literal_matches_kernel(
    const std::vector<std::string>& texts,
    const std::vector<std::string>& keywords) {
    const std::size_t n = texts.size();
    std::int64_t* out = new std::int64_t[n];
    {
        nb::gil_scoped_release release;
        AsciiAhoCorasick ac;
        if (!build_automaton(ac, keywords)) {
            for (std::size_t i = 0; i < n; ++i) {
                out[i] = -2;
            }
        } else {
            for (std::size_t i = 0; i < n; ++i) {
                const std::string& text = texts[i];
                if (!is_ascii_str(text)) {
                    out[i] = -2;
                    continue;
                }
                const std::size_t len = text.size();
                std::int32_t state = 0;
                std::int64_t best = -1;
                for (std::size_t pos = 0; pos < len; ++pos) {
                    const unsigned char ch = ascii_lower(static_cast<unsigned char>(text[pos]));
                    state = ac.nodes[state].next[ch];
                    std::int32_t out_idx = ac.nodes[state].out_head;
                    while (out_idx != -1) {
                        const auto& entry = ac.outputs[out_idx];
                        if (best == -1 || entry.priority < best) {
                            const std::size_t start = pos + 1 - entry.len;
                            const bool left_ok = start == 0 || !is_ascii_word_byte(static_cast<unsigned char>(text[start - 1]));
                            const bool right_ok = pos + 1 == len || !is_ascii_word_byte(static_cast<unsigned char>(text[pos + 1]));
                            if (left_ok && right_ok) {
                                best = entry.priority;
                            }
                        }
                        out_idx = entry.prev;
                    }
                }
                out[i] = best;
            }
        }
    }
    nb::capsule owner(out, [](void* p) noexcept { delete[] static_cast<std::int64_t*>(p); });
    return nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>(out, {n}, owner);
}

inline std::string collapse_and_strip_ascii(std::string_view input) {
    std::string out;
    out.reserve(input.size());
    bool in_space = true;
    for (unsigned char c : input) {
        if (is_ascii_space_byte(c)) {
            if (!in_space) {
                out.push_back(' ');
                in_space = true;
            }
        } else {
            out.push_back(static_cast<char>(c));
            in_space = false;
        }
    }
    if (!out.empty() && out.back() == ' ') {
        out.pop_back();
    }
    return out;
}

inline std::pair<std::vector<std::string>, std::vector<std::int64_t>>
remove_literal_keywords_kernel(
    const std::vector<std::string>& texts,
    const std::vector<std::vector<std::string>>& keyword_groups) {
    const std::size_t n = texts.size();
    std::vector<std::string> results(n);
    std::vector<std::int64_t> fallback_indices;

    {
        nb::gil_scoped_release release;
        std::vector<AsciiAhoCorasick> automata(keyword_groups.size());
        bool all_ok = true;
        for (std::size_t g = 0; g < keyword_groups.size(); ++g) {
            if (!build_automaton(automata[g], keyword_groups[g])) {
                all_ok = false;
                break;
            }
        }

        if (!all_ok) {
            fallback_indices.reserve(n);
            for (std::size_t i = 0; i < n; ++i) {
                fallback_indices.push_back(static_cast<std::int64_t>(i));
            }
        } else {
            std::vector<std::int64_t> best_prio;
            std::vector<std::size_t> best_len;
            std::string current;
            std::string next_buf;
            constexpr std::int64_t kNoMatch = std::numeric_limits<std::int64_t>::max();

            for (std::size_t i = 0; i < n; ++i) {
                const std::string& orig = texts[i];
                if (!is_ascii_str(orig)) {
                    fallback_indices.push_back(static_cast<std::int64_t>(i));
                    continue;
                }
                current = orig;
                for (std::size_t g = 0; g < automata.size(); ++g) {
                    const auto& ac = automata[g];
                    const std::size_t len = current.size();
                    if (len == 0) {
                        break;
                    }
                    best_prio.assign(len, kNoMatch);
                    best_len.assign(len, 0);
                    bool any_hit = false;

                    std::int32_t state = 0;
                    for (std::size_t pos = 0; pos < len; ++pos) {
                        const unsigned char ch = ascii_lower(static_cast<unsigned char>(current[pos]));
                        state = ac.nodes[state].next[ch];
                        std::int32_t out_idx = ac.nodes[state].out_head;
                        while (out_idx != -1) {
                            const auto& entry = ac.outputs[out_idx];
                            const std::size_t start = pos + 1 - entry.len;
                            if (entry.priority < best_prio[start]) {
                                const bool left_ok = start == 0 || !is_ascii_word_byte(static_cast<unsigned char>(current[start - 1]));
                                const bool right_ok = pos + 1 == len || !is_ascii_word_byte(static_cast<unsigned char>(current[pos + 1]));
                                if (left_ok && right_ok) {
                                    best_prio[start] = entry.priority;
                                    best_len[start] = entry.len;
                                    any_hit = true;
                                }
                            }
                            out_idx = entry.prev;
                        }
                    }

                    if (any_hit) {
                        next_buf.clear();
                        next_buf.reserve(len);
                        std::size_t pos = 0;
                        while (pos < len) {
                            if (best_prio[pos] != kNoMatch) {
                                pos += std::max<std::size_t>(best_len[pos], 1);
                            } else {
                                next_buf.push_back(current[pos]);
                                ++pos;
                            }
                        }
                        current.swap(next_buf);
                    }
                    if (g + 1 < automata.size()) {
                        current = collapse_and_strip_ascii(current);
                    }
                }
                results[i] = collapse_and_strip_ascii(current);
            }
        }
    }

    return {std::move(results), std::move(fallback_indices)};
}

}
