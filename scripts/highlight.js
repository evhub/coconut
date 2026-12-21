// Syntax highlighting for Coconut code in the browser, for the playground's editor.
//
// This runs the state tables of Coconut's own Pygments lexer (which build.py exports into the page), the same way
// Pygments' RegexLexer does, so the editor gets the same token classes, and so the same colors (from
// stylesheets/pygments.css), as the examples that build.py highlights with Pygments.

(function (root) {
  "use strict";

  function escapeHtml(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function makeHighlighter(tables) {
    var regexes = tables.patterns.map(function (pattern) {
      return new RegExp(pattern[0], "muy" + pattern[1]);
    });
    var states = tables.states;

    // lexes text starting in the given state, adding [token class, text] pairs to tokens
    function lex(text, state, tokens) {
      var stack = [state];
      var rules = states[state];
      var pos = 0;
      while (pos < text.length) {
        var matched = false;
        for (var i = 0; i < rules.length; i++) {
          var rule = rules[i];
          var regex = regexes[rule[0]];
          regex.lastIndex = pos;
          var match = regex.exec(text);
          if (match === null || (match[0] === "" && rule[2] === null)) {
            continue;
          }
          var action = rule[1];
          if (typeof action === "string") {
            tokens.push([action, match[0]]);
          } else if (action !== null) {
            addGroups(text, match, action, tokens);
          }
          pos += match[0].length;
          var newState = rule[2];
          if (typeof newState === "number") {
            // (pops that many states, but never the root one)
            stack.length = -newState >= stack.length ? 1 : stack.length + newState;
          } else if (newState !== null) {
            newState.forEach(function (name) {
              if (name === "#pop") {
                if (stack.length > 1) {
                  stack.pop();
                }
              } else {
                stack.push(name === "#push" ? stack[stack.length - 1] : name);
              }
            });
          }
          rules = states[stack[stack.length - 1]];
          matched = true;
          break;
        }
        if (!matched) {
          // (as in Pygments, a line that can't be lexed starts over in the root state on the next line)
          if (text[pos] === "\n") {
            stack = ["root"];
            rules = states.root;
            tokens.push(["w", "\n"]);
          } else {
            // (Pygments' Error token, left unstyled, since its border would take up space in the editor)
            tokens.push(["", text[pos]]);
          }
          pos++;
        }
      }
    }

    // like Pygments' bygroups: each group of the match gets its own token class
    function addGroups(text, match, actions, tokens) {
      var end = match.index + match[0].length;
      var pos = match.index;
      for (var i = 0; i < actions.length; i++) {
        var span = match.indices[i + 1];
        if (!span || span[0] === span[1] || span[0] < pos) {
          continue;
        }
        // (unlike Pygments, keep any text that isn't in a group, so the highlighted text always matches the editor's)
        if (span[0] > pos) {
          tokens.push(["", text.slice(pos, span[0])]);
        }
        var groupText = match[i + 1];
        var action = actions[i];
        if (action === null || typeof action === "string") {
          tokens.push([action || "", groupText]);
        } else {
          lex(groupText, action.using, tokens);
        }
        pos = span[1];
      }
      if (pos < end) {
        tokens.push(["", text.slice(pos, end)]);
      }
    }

    // returns the tokens of the given code as [token class, text] pairs
    function tokenize(code) {
      var tokens = [];
      lex(code, "root", tokens);
      return tokens;
    }

    // returns the given code as HTML, with a span for each token, like Pygments' HtmlFormatter
    function highlight(code) {
      var html = "";
      var tokens = tokenize(code);
      for (var i = 0; i < tokens.length; i++) {
        var tokenClass = tokens[i][0];
        var tokenText = tokens[i][1];
        // (merging tokens of the same class, as Pygments does)
        while (i + 1 < tokens.length && tokens[i + 1][0] === tokenClass) {
          tokenText += tokens[++i][1];
        }
        html += tokenClass ? '<span class="' + tokenClass + '">' + escapeHtml(tokenText) + "</span>" : escapeHtml(tokenText);
      }
      return html;
    }

    return { tokenize: tokenize, highlight: highlight };
  }

  if (typeof module === "object" && module.exports) {
    module.exports = makeHighlighter;
  } else {
    root.makeCoconutHighlighter = makeHighlighter;
  }
})(this);
