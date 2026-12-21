// ```juxt code blocks and `juxt ...` inline code for Logseq, coloured like ble.sh colours a bash line,
// including the {placeholder} layer of dotfiles/common/bash/blerc: every {name}
// and the --name flag and axis references that belong to it share one colour.
// Copy into <graph>/logseq/custom.js (or append to it) and restart Logseq.
(() => {
  "use strict";

  const BUILTINS = new Set(("alias bg bind builtin cd command compgen complete declare echo " +
    "enable eval exec exit export false fg getopts hash help history jobs kill let local " +
    "printf pushd popd pwd read readonly return set shift shopt source test trap true type " +
    "typeset ulimit umask unalias unset wait .").split(" "));
  const KEYWORDS = new Set(("if then elif else fi for while until do done case esac in " +
    "function select time ! { }").split(" "));
  // After these the next word is a command again.
  const BEFORE_COMMAND = new Set("if then elif else while until do time ! {".split(" "));

  // ble.sh's default faces (ble/color/defface), 256-colour numbers as hex.
  const CSS = `
    .CodeMirror .cm-juxt-command   { color: #13a10e; }  /* command_file: green */
    .CodeMirror .cm-juxt-builtin   { color: #c50f1f; }  /* command_builtin: red */
    .CodeMirror .cm-juxt-keyword   { color: #3b78ff; }  /* command_keyword: blue */
    .CodeMirror .cm-juxt-option    { color: #0f9b9b; }  /* argument_option: teal */
    .CodeMirror .cm-juxt-arg       { color: inherit; }
    .CodeMirror .cm-juxt-quoted    { color: inherit; }  /* ble.sh: green, too loud here */
    .CodeMirror .cm-juxt-quote     { color: inherit; font-weight: bold; }
    .CodeMirror .cm-juxt-escape    { color: #b4009e; }
    .CodeMirror .cm-juxt-param     { color: #af5faf; }  /* 133 */
    .CodeMirror .cm-juxt-varname   { color: #ff5f00; }  /* 202 */
    .CodeMirror .cm-juxt-delimiter { font-weight: bold; }
    .CodeMirror .cm-juxt-comment   { color: #6c6c6c; }  /* 242 */
    .CodeMirror .cm-juxt-glob      { color: #ff0087; font-weight: bold; }  /* 198 */
    .CodeMirror .cm-juxt-brace     { color: #00afaf; font-weight: bold; }  /* 37 */
    .CodeMirror .cm-juxt-tilde     { color: #5f5fff; font-weight: bold; }  /* 63 */
  `;

  // ---- Port of the {btmux-vars} highlight layer in blerc. Keep the two in step.

  // xterm 203 208 178 141 33 205 80 173, as in _ble_btmux_palette.
  const PALETTE = ["#ff5f5f", "#ff8700", "#d7af00", "#af87ff",
    "#0087ff", "#ff5faf", "#5fd7d7", "#d7875f"];

  function hashIndex(name) {
    let h = 0;
    for (const c of name) h = (h * 31 + c.codePointAt(0)) % 1000003;
    h = (h * 2654435761) % 1000003;
    return h % PALETTE.length;
  }

  // Each name starts at its hash and probes to the next unused colour, in order
  // of first appearance.
  function assignColors(names) {
    const colors = new Map();
    const used = new Set();
    for (const name of names) {
      if (colors.has(name)) continue;
      let i = hashIndex(name);
      if (used.size < PALETTE.length) {
        while (used.has(i)) i = (i + 1) % PALETTE.length;
        used.add(i);
      }
      colors.set(name, i);
    }
    return colors;
  }

  // The [{from, to, color}] ranges of one command, sorted by position.
  function placeholderMarks(text) {
    const braces = [...text.matchAll(/\{(?:\*\*)?([A-Za-z_]\w*)\}/g)];
    if (!braces.length) return [];
    const colors = assignColors(braces.map((m) => m[1]));
    const marks = [];
    const mark = (from, length, name) =>
      marks.push({ from, to: from + length, color: colors.get(name) });

    for (const m of braces) mark(m.index, m[0].length, m[1]);

    for (const name of colors.keys()) {
      const flag = new RegExp(`--${name.replace(/_/g, "-")}(?![A-Za-z0-9_-])`, "g");
      for (const m of text.matchAll(flag)) mark(m.index, m[0].length, name);
    }

    const lists = /--(?:window-by|zip|axis-h|axis-v|grid)((?:\s+[^\s-]\S*)*)/g;
    for (const m of text.matchAll(lists)) {
      const start = m.index + m[0].length - m[1].length;
      for (const w of m[1].matchAll(/\S+/g)) {
        const name = w[0].replace(/-/g, "_");
        if (colors.has(name)) mark(start + w.index, w[0].length, name);
      }
    }
    return marks.sort((a, b) => a.from - b.from);
  }

  // ble.sh colours the whole input line, so a flag may come before its
  // {placeholder}: collect the command, following trailing backslashes.
  function commandText(stream) {
    const lines = [stream.string];
    while (/\\$/.test(lines[lines.length - 1])) {
      const next = stream.lookAhead(lines.length);
      if (next === undefined) break;
      lines.push(next);
    }
    return lines.join("\n");
  }

  // Lay the marks over the bash tokens, splitting a token where a mark begins
  // or ends.
  function overlay(stream, state) {
    let { pending } = state;
    if (!pending) {
      const style = token(stream, state);
      pending = { end: stream.pos, style };
      stream.pos = stream.start;
    }
    const at = state.offset + stream.pos;
    const mark = state.marks.find((m) => m.to > at);
    let end = pending.end;
    let style = pending.style;
    if (mark && mark.from <= at) {
      end = Math.min(end, mark.to - state.offset);
      style = `juxt-ph${mark.color}`;
    } else if (mark) {
      end = Math.min(end, mark.from - state.offset);
    }
    stream.pos = end;
    state.pending = end < pending.end ? pending : null;
    return style;
  }

  function variable(stream, state) {
    // Called with "$" next.  Emits "$" / "${", then the name, then "}".
    stream.next();
    if (stream.eat("{")) state.braced = true;
    state.expect = "name";
    return "juxt-param";
  }

  function token(stream, state) {
    if (state.expect === "name") {
      state.expect = state.braced ? "close" : null;
      if (stream.match(/^([A-Za-z_]\w*|[0-9@*#?$!-])/)) return "juxt-varname";
    }
    if (state.expect === "close") {
      state.expect = null;
      state.braced = false;
      if (stream.eat("}")) return "juxt-param";
    }

    if (state.quote) {
      const q = state.quote;
      if (stream.eat(q === "$'" ? "'" : q)) {
        state.quote = null;
        return "juxt-quote";
      }
      if (q === '"') {
        if (stream.match(/^\\[$`"\\]/)) return "juxt-escape";
        if (stream.match(/^\$(?=[{A-Za-z_0-9@*#?$!-])/, false)) return variable(stream, state);
        stream.next();
        stream.eatWhile(/[^"\\$]/);
      } else if (q === "$'") {
        if (stream.match(/^\\./)) return "juxt-escape";
        stream.next();
        stream.eatWhile(/[^'\\]/);
      } else {
        stream.eatWhile(/[^']/);
      }
      return "juxt-quoted";
    }

    if (stream.eatSpace()) {
      state.wordStart = true;
      return null;
    }
    const atStart = state.wordStart;
    state.wordStart = false;

    if (atStart && stream.peek() === "#") {
      stream.skipToEnd();
      return "juxt-comment";
    }
    if (stream.match(/^\\$/)) {
      state.continued = true;
      return "juxt-escape";
    }
    if (stream.match(/^(\|\||&&|;;|>>|<<|[;|&()<>])/)) {
      const redirect = /[<>]/.test(stream.current());
      state.wordStart = true;
      if (!redirect) state.command = true;
      return "juxt-delimiter";
    }

    if (atStart && state.command) {
      if (stream.match(/^[A-Za-z_]\w*(?==)/)) {
        state.assignment = true;
        return "juxt-varname";
      }
      const word = stream.match(/^[^\s;|&()<>'"\\$]+/);
      if (word) {
        const name = word[0];
        state.command = BEFORE_COMMAND.has(name);
        if (KEYWORDS.has(name)) return "juxt-keyword";
        return BUILTINS.has(name) ? "juxt-builtin" : "juxt-command";
      }
      state.command = false;
    }
    if (state.assignment && stream.eat("=")) {
      state.assignment = false;
      state.command = false;
      // "FOO=bar juxt": the word after the value is still the command.
      state.afterValue = true;
      return "juxt-delimiter";
    }
    if (state.afterValue && atStart) {
      state.afterValue = false;
      state.command = true;
      state.wordStart = true;
      return token(stream, state);
    }

    if (atStart && stream.match(/^--?[^\s=;|&()<>'"\\$]*/)) {
      state.option = true;
      return "juxt-option";
    }
    if (state.option && stream.eat("=")) {
      state.option = false;
      return "juxt-delimiter";
    }
    state.option = false;

    if (stream.match("$'")) { state.quote = "$'"; return "juxt-quote"; }
    if (stream.eat('"')) { state.quote = '"'; return "juxt-quote"; }
    if (stream.eat("'")) { state.quote = "'"; return "juxt-quote"; }
    if (stream.match(/^\\./)) return "juxt-escape";
    if (stream.match(/^\$(?=[{A-Za-z_0-9@*#?$!-])/, false)) return variable(stream, state);
    if (atStart && stream.eat("~")) return "juxt-tilde";
    if (stream.match(/^(\*+|\?|\[[^\]\s]+\])/)) return "juxt-glob";

    // {a,b}, {1..3} and juxt's own {placeholder}.
    if (stream.match(/^\{(?=[^{}\s]*\})/)) {
      state.brace += 1;
      return "juxt-brace";
    }
    if (state.brace && stream.eat("}")) {
      state.brace -= 1;
      return "juxt-brace";
    }
    if (state.brace && (stream.eat(",") || stream.match(".."))) return "juxt-brace";

    stream.next();
    stream.eatWhile(state.brace ? /[^\s;|&()<>'"\\$*?[{},.]/ : /[^\s;|&()<>'"\\$*?[{}]/);
    return "juxt-arg";
  }

  const mode = () => ({
    startState: () => ({
      command: true, wordStart: true, quote: null, expect: null, braced: false,
      brace: 0, option: false, assignment: false, afterValue: false, continued: false,
      marks: [], offset: 0, length: 0, pending: null,
    }),
    token(stream, state) {
      if (stream.sol()) {
        if (state.continued) {
          state.offset += state.length + 1;
        } else {
          state.marks = placeholderMarks(commandText(stream));
          state.offset = 0;
        }
        state.length = stream.string.length;
      }
      if (stream.sol() && !state.quote) {
        // A new line starts a new command unless the last one ended in "\".
        if (!state.continued) state.command = true;
        Object.assign(state, {
          wordStart: true, continued: false, brace: 0, option: false,
          assignment: false, afterValue: false, expect: null, braced: false,
        });
      }
      return overlay(stream, state);
    },
    blankLine(state) {
      state.continued = false;
    },
  });

  function install(CodeMirror) {
    CodeMirror.defineMode("juxt", mode);
    // Blocks drawn before this ran were created without the mode.
    document.querySelectorAll(".CodeMirror").forEach((el) => {
      const cm = el.CodeMirror;
      if (cm && cm.getOption("mode") === "juxt") cm.setOption("mode", "juxt");
    });
  }

  // ---- Inline code.  Logseq draws it as a plain <code>, without CodeMirror.

  // The parts of CodeMirror's StringStream that the mode uses, for one line.
  // Our own, as CodeMirror is not loaded until a fenced block is drawn.
  class LineStream {
    constructor(string) { Object.assign(this, { string, pos: 0, start: 0 }); }
    sol() { return this.pos === 0; }
    peek() { return this.string[this.pos]; }
    next() { return this.string[this.pos++]; }
    current() { return this.string.slice(this.start, this.pos); }
    lookAhead() { return undefined; }
    skipToEnd() { this.pos = this.string.length; }
    eat(ch) { return this.peek() === ch ? this.next() : undefined; }
    eatWhile(re) {
      const from = this.pos;
      while (this.pos < this.string.length && re.test(this.peek())) this.pos++;
      return this.pos > from;
    }
    eatSpace() { return this.eatWhile(/\s/); }
    match(pattern, consume = true) {
      const rest = this.string.slice(this.pos);
      const found = typeof pattern === "string"
        ? (rest.startsWith(pattern) ? [pattern] : null)
        : rest.match(pattern);
      if (found && consume) this.pos += found[0].length;
      return found;
    }
  }

  function paint(code) {
    const text = code.textContent;
    // Painted already, not a juxt command, or a block's own <pre><code>.
    if (code.firstElementChild || !/^juxt\s/.test(text) || code.closest("pre")) return;
    const { startState, token: next } = mode();
    const state = startState();
    const stream = new LineStream(text);
    const parts = [];
    while (stream.pos < text.length) {
      stream.start = stream.pos;
      const name = next(stream, state);
      const part = stream.current();
      if (!name) {
        parts.push(part);
        continue;
      }
      const span = document.createElement("span");
      span.className = `cm-${name}`;
      span.textContent = part;
      parts.push(span);
    }
    code.classList.add("juxt-inline");
    code.replaceChildren(...parts);
  }

  function paintWithin(node) {
    const element = node.nodeType === 1 ? node : node.parentElement;
    if (!element) return;
    const outer = element.closest("code");
    if (outer) paint(outer);
    else element.querySelectorAll("code").forEach(paint);
  }

  // Blocks are drawn and redrawn as you scroll and edit, so watch the page.
  new MutationObserver((mutations) => {
    for (const m of mutations) {
      if (m.type === "characterData") paintWithin(m.target);
      else m.addedNodes.forEach(paintWithin);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  paintWithin(document.body);

  const style = document.createElement("style");
  const faces = CSS + PALETTE.map(
    (color, i) => `.CodeMirror .cm-juxt-ph${i} { color: ${color}; }`).join("\n");
  // The same faces for fenced blocks and for inline code.
  style.textContent = faces.replace(/\.CodeMirror /g, ":is(.CodeMirror, code.juxt-inline) ");
  document.head.appendChild(style);

  // Logseq loads CodeMirror lazily, with the first code block it draws, so
  // catch the assignment of window.CodeMirror instead of expecting it here.
  if (window.CodeMirror) {
    install(window.CodeMirror);
  } else {
    let value;
    Object.defineProperty(window, "CodeMirror", {
      configurable: true,
      enumerable: true,
      get: () => value,
      set: (cm) => {
        value = cm;
        install(cm);
      },
    });
  }
})();
