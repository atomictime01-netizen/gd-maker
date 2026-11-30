"""The grammar the section model samples with in run R (kaggle/m5r_section_model.py, Grammar): it must accept
real sections word by word, refuse what section_tokens.decode refuses, and apply the length rule of
docs/M5_REDESIGN.md section 18. Runs without PyTorch (the script is loaded with M5R_NO_TORCH)."""
import importlib.util
import json
from pathlib import Path

import pytest

from gdmaker.generate import section_tokens as T

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def script():
    mp = pytest.MonkeyPatch()
    mp.setenv("M5R_NO_TORCH", "1")
    spec = importlib.util.spec_from_file_location("m5r_section_model", ROOT / "kaggle" / "m5r_section_model.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mp.undo()
    return mod


def _section(**changes):
    sec = {"mode": "cube", "speed": "1x", "mini": False, "upside_down": False, "length": 600.0, "sim": "pass",
           "spawn_y": 135.0,
           "rects": [[-30.0, 0.0, 34.5, 30.0], [120.0, -15.0, 150.0, 1.5], [120.0, 60.0, 600.5, 61.5]],
           "objects": [[8, 105.0, 15.0, 0, 0, 0, []], [39, 300.5, 6.0, 180, 0, 1, []],
                       [36, 300.5, 90.0, 0, 0, 0, [["32", "0.75"], ["99", "1"]]], [1705, 640.0, 45.0, 37, 1, 0, []]],
           "presses": [[61.3, 1, 142, 16, 17], [240.0, 1, 200, 23, 24]]}
    sec.update(changes)
    return T.words_of(sec, "hard")


def _walk(script, words, vocab, words_left=1000):
    """Feed the layout words of ``words`` to a Row; returns the row and the kinds seen, word by word."""
    g = script.Grammar(vocab)
    index = {w: i for i, w in enumerate(vocab)}
    cut = words.index("JEND") + 1
    row, kinds = g.start(words[:cut]), []
    for w in words[cut:]:
        k = row.kind(words_left)
        kinds.append((w, k, index[w] in g.kinds[k]))
        row.push(w)
    return row, kinds


def test_grammar_accepts_a_real_section_word_by_word(script):
    words = _section()
    vocab = T.build_vocab([words])
    row, kinds = _walk(script, words, vocab)
    assert all(ok for _, _, ok in kinds), [k for k in kinds if not k[2]]
    assert row.ended_by == "model"
    assert {k for _, k, _ in kinds} >= {"item", "item+eos", "N", "F", "mod0", "mod1", "mod2", "mod3"}


def test_length_rule(script):
    # length 28 blocks (840 units): the layout reaches 655, short of the last 2 blocks, so EOS is refused
    words = _section(length=812.5)
    vocab = T.build_vocab([words])
    row, kinds = _walk(script, words, vocab)
    assert kinds[-1] == ("EOS", "item", False)
    # length 5 blocks: once an item starts more than 10 blocks past the end (the object at 640), only EOS
    words = _section(length=150.0)
    row, kinds = _walk(script, words, T.build_vocab([words]))
    assert kinds[-1] == ("EOS", "eos", True) and row.ended_by == "far past the end"
    assert all(k != "eos" for _, k, _ in kinds[:-1])


def test_no_rectangle_of_zero_size_and_the_word_limit(script):
    words = _section()
    vocab = T.build_vocab([words] + [["N0", "F0", "F1"]])
    g = script.Grammar(vocab)
    row = g.start(words[:words.index("JEND") + 1])
    for w in ["R", "N3", "F0", "N3", "F0", "N0"]:          # step right, bottom, then a width of N0 ...
        row.push(w)
    allowed = {vocab[i] for i in g.kinds[row.kind(100)]}
    assert "F0" not in allowed and "F1" in allowed           # ... cannot be followed by F0
    for w in ["F1", "N0"]:                                   # width 0.5; height N0 ...
        row.push(w)
    assert "F0" not in {vocab[i] for i in g.kinds[row.kind(100)]}
    row.push("F1")
    assert row.item is None and row.kind(12) == "eos" and row.kind(13) in ("item", "item+eos")
    row.push("O8")                                           # an object with 5 words left: numbers only
    assert row.kind(6) == "mod0" and row.kind(5) == "N"


def test_grammar_on_the_real_training_file(script):
    """Every real section is grammatical; the length rule holds for nearly all (not a dataset-free test:
    skipped without data/sections/s1/kaggle/section_tokens.json)."""
    path = ROOT / "data" / "sections" / "s1" / "kaggle" / "section_tokens.json"
    if not path.exists():
        pytest.skip("no training file")
    data = json.loads(path.read_text(encoding="utf-8"))
    vocab, bad_grammar, bad_length = data["vocab"], 0, 0
    g = script.Grammar(vocab)
    jend = vocab.index("JEND")
    seqs = data["train"][:2000]
    for seq in seqs:
        cut = seq.index(jend) + 1 if jend in seq else seq.index(vocab.index("J?")) + 1
        row = g.start([vocab[t] for t in seq[:cut]])
        for t in seq[cut:]:
            k = row.kind(10 ** 6)
            if t not in g.kinds[k]:
                grammar_only = k in ("item", "eos") and (t == 2 or k == "eos")
                bad_length += grammar_only
                bad_grammar += not grammar_only
                break
            row.push(vocab[t])
    assert bad_grammar == 0
    assert bad_length <= 0.06 * len(seqs)      # 4.5% of real sections end on a long empty stretch (§18)
