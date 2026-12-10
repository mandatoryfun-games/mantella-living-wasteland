"""The pages' one drop-down: a text box that narrows a list of choices as it is typed in.

A browser draws the list of a <select> or a <datalist> itself, in the system's look and at the system's size:
it cannot be styled, and in a headset its rows are too small to hit. picker_html() gives a box with a list
the page draws: type to narrow it, pick with a click or with the arrow keys and Enter, Escape to leave it as
it was. What is picked is carried by a hidden input under the field's own name, so the form posts exactly
what a <select> of that name would.

The script is one set of listeners on the document (nothing is set up per box), so a box that arrives after
the page has loaded - the bar of a Gradio page - works too, and a page with hundreds of boxes costs nothing
until one is opened. Choices are read, once per box, from a JSON block inside it or from a block shared by
many boxes (choices_html).
"""
import html as _html
import json

# how many choices a list shows at once; the rest are reached by typing
SHOWN_AT_ONCE = 200

PICKER_CSS = """
.mt-picker { position: relative; display: flex; flex: 1 1 auto; min-width: 0; }
.mt-picker input.mt-picker-box {
  flex: 1 1 auto; width: 100%; min-width: 0; min-height: 44px; margin: 0; font: inherit; line-height: 1.3;
  color: var(--mt-bright); background: var(--mt-input-bg); border: 2px solid var(--mt-input-line);
  border-radius: var(--mt-ctl-radius); padding: 0.3em 2.6em 0.3em 0.6em; text-overflow: ellipsis; box-shadow: none; }
.mt-picker input.mt-picker-box:focus { outline: 3px solid var(--mt-focus); outline-offset: 1px;
  border-color: var(--mt-focus); }
.mt-picker button.mt-picker-open {
  position: absolute; top: 2px; right: 2px; bottom: 2px; width: 2.4em; min-width: 0; min-height: 0; margin: 0;
  padding: 0; display: flex; align-items: center; justify-content: center; font: inherit; line-height: 1;
  color: var(--mt-text); background: var(--mt-chip); border: 0; border-left: 1px solid var(--mt-input-line);
  border-radius: 0; cursor: pointer; }
.mt-picker button.mt-picker-open:hover { color: var(--mt-hover-text); background: var(--mt-hover-bg); }
.mt-picker button.mt-picker-open::before {
  content: ""; width: 0.55em; height: 0.55em; margin-top: -0.3em; border: solid currentColor;
  border-width: 0 3px 3px 0; transform: rotate(45deg); }
.mt-picker .mt-picker-list {
  position: absolute; z-index: 60; top: 100%; left: 0; right: 0; min-width: min(16em, 90vw); margin: 4px 0 0;
  padding: 0; max-height: min(15em, 60vh); overflow-y: auto; text-align: left; font: inherit;
  color: var(--mt-text); background: var(--mt-input-bg); border: 2px solid var(--mt-focus);
  border-radius: var(--mt-ctl-radius); box-shadow: 0 12px 32px rgba(0, 0, 0, 0.75);
  scrollbar-color: var(--mt-line) var(--mt-input-bg); }
.mt-picker .mt-picker-list[hidden] { display: none; }
.mt-picker .mt-picker-title {
  position: sticky; top: 0; padding: 0.3em 0.7em; font-family: var(--mt-mono); font-size: 0.8em;
  color: var(--mt-dim); background: var(--mt-chip); border-bottom: 1px solid var(--mt-rule); }
.mt-picker [role=option] {
  display: block; min-height: 44px; padding: 0.4em 0.7em; line-height: 1.3; cursor: pointer;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--mt-text); }
.mt-picker [role=option][aria-selected=true] { color: var(--mt-bright); font-weight: 700; }
.mt-picker [role=option][aria-selected=true]::before { content: "\\2713\\00a0"; }
.mt-picker [role=option].mt-active { color: var(--mt-hover-text); background: var(--mt-hover-bg); }
.mt-picker .mt-picker-note { padding: 0.5em 0.7em; color: var(--mt-dim); font-size: 0.85em; }
.mt-picker .mt-picker-said { position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip-path: inset(50%); white-space: nowrap; }
"""

# Listeners on the document; a box is found from the event, and what it needs is kept on its element.
PICKER_JS = """
(function () {
  if (window.mtPickerReady) { return; }
  window.mtPickerReady = true;
  var LIMIT = %d, shared = {};

  function rootOf(node) { return node && node.closest ? node.closest('.mt-picker') : null; }
  function boxOf(root) { return root.querySelector('input.mt-picker-box'); }
  function carrierOf(root) { return root.querySelector('input[type=hidden]'); }
  function listOf(root) { return root.querySelector('.mt-picker-list'); }
  function isOpen(root) { return !listOf(root).hidden; }
  function isFree(root) { return root.hasAttribute('data-free'); }

  function read(holder) {
    var flat = [];
    try {
      JSON.parse(holder.textContent).forEach(function (group, at) {
        group[1].forEach(function (choice) {
          flat.push({ value: choice[0], label: choice[1], group: group[0], at: at, low: String(choice[1]).toLowerCase() });
        });
      });
    } catch (error) { /* no choices: the list says so */ }
    return flat;
  }

  // the choices of a box, read the first time they are wanted
  function choices(root) {
    if (root.mtChoices) { return root.mtChoices; }
    var flat, from = root.getAttribute('data-source');
    if (from) {
      if (!shared[from]) { shared[from] = read(document.getElementById(from) || { textContent: '[]' }); }
      flat = shared[from].slice();
    } else {
      flat = read(root.querySelector('script.mt-picker-data') || { textContent: '[]' });
    }
    var now = carrierOf(root).value;
    if (now && !isFree(root) && !flat.some(function (c) { return c.value === now; })) {
      // what is set is not one of the choices: it stays one, first
      flat.unshift({ value: now, label: boxOf(root).value || now, group: '', at: -1, low: (boxOf(root).value || now).toLowerCase() });
    }
    root.mtChoices = flat;
    return flat;
  }

  function say(root, text) {
    var said = root.querySelector('.mt-picker-said');
    if (!said) {
      said = document.createElement('span');
      said.className = 'mt-picker-said';
      said.setAttribute('role', 'status');
      root.appendChild(said);
    }
    said.textContent = text;
  }

  function mark(root, option) {
    var list = listOf(root), box = boxOf(root), was = list.querySelector('.mt-active');
    if (was) { was.classList.remove('mt-active'); }
    if (option) {
      option.classList.add('mt-active');
      box.setAttribute('aria-activedescendant', option.id);
      // brought into sight inside the list only: the page itself must not move (room is left above for a
      // group's title, which stays at the top of the list)
      var top = option.offsetTop, bottom = top + option.offsetHeight;
      if (top - 44 < list.scrollTop) { list.scrollTop = Math.max(0, top - 44); }
      else if (bottom > list.scrollTop + list.clientHeight) { list.scrollTop = bottom - list.clientHeight; }
    } else {
      box.removeAttribute('aria-activedescendant');
    }
  }

  // draws the list for what is typed (every word typed must be in the choice); '' draws all of it
  function draw(root, typed) {
    var list = listOf(root), all = choices(root), now = carrierOf(root).value;
    var words = typed.toLowerCase().split(/\\s+/).filter(Boolean);
    var found = all.filter(function (c) { return words.every(function (w) { return c.low.indexOf(w) !== -1; }); });
    if (words.length) {
      // within a group: the choices that begin with what is typed, then those with a word that does, then the rest
      var whole = words.join(' ');
      var rank = function (c) { return c.low.indexOf(whole) === 0 ? 0 : c.low.indexOf(' ' + whole) !== -1 ? 1 : 2; };
      found = found.map(function (c, i) { return { c: c, i: i, rank: rank(c) }; })
        .sort(function (a, b) { return a.c.at - b.c.at || a.rank - b.rank || a.i - b.i; })
        .map(function (entry) { return entry.c; });
    }
    list.textContent = '';
    var group = null, holder = list, picked = null;
    found.slice(0, LIMIT).forEach(function (c, i) {
      if (c.group !== group) {
        group = c.group;
        holder = list;
        if (group) {
          holder = document.createElement('div');
          holder.setAttribute('role', 'group');
          holder.setAttribute('aria-label', group);
          var title = document.createElement('div');
          title.className = 'mt-picker-title';
          title.setAttribute('aria-hidden', 'true');
          title.textContent = group;
          holder.appendChild(title);
          list.appendChild(holder);
        }
      }
      var option = document.createElement('div');
      option.setAttribute('role', 'option');
      option.id = list.id + '-' + i;
      option.mtChoice = c;
      option.textContent = c.label;
      var chosen = !isFree(root) && c.value === now;
      option.setAttribute('aria-selected', chosen ? 'true' : 'false');
      if (chosen) { picked = option; }
      holder.appendChild(option);
    });
    var note = '';
    if (!found.length) { note = 'Nothing matches. Type something else.'; }
    else if (found.length > LIMIT) { note = (found.length - LIMIT) + ' more: type a few letters to narrow the list.'; }
    if (note) {
      var line = document.createElement('div');
      line.className = 'mt-picker-note';
      line.textContent = note;
      list.appendChild(line);
    }
    say(root, found.length ? found.length + (found.length === 1 ? ' choice.' : ' choices.') : note);
    return { first: list.querySelector('[role=option]'), picked: picked };
  }

  function open(root, typed) {
    document.querySelectorAll('.mt-picker').forEach(function (other) { if (other !== root && isOpen(other)) { close(other); } });
    var drawn = draw(root, typed);
    listOf(root).hidden = false;
    boxOf(root).setAttribute('aria-expanded', 'true');
    // typing marks the first match; a list opened whole marks what is set, in the middle of the list
    mark(root, typed ? drawn.first : drawn.picked);
    if (!typed && drawn.picked) {
      var list = listOf(root);
      list.scrollTop = Math.max(0, drawn.picked.offsetTop - (list.clientHeight - drawn.picked.offsetHeight) / 2);
    }
  }

  function close(root) {
    listOf(root).hidden = true;
    boxOf(root).setAttribute('aria-expanded', 'false');
    boxOf(root).removeAttribute('aria-activedescendant');
  }

  // the box shows what is set again, whatever was typed and not picked
  function settle(root) {
    if (isFree(root)) { return; }
    var now = carrierOf(root).value, box = boxOf(root);
    var set = choices(root).filter(function (c) { return c.value === now; })[0];
    box.value = set ? set.label : (box.getAttribute('data-shown') || '');
  }

  function pick(root, option) {
    var choice = option.mtChoice, carrier = carrierOf(root), box = boxOf(root);
    carrier.value = choice.value;
    box.value = choice.label;
    box.setAttribute('data-shown', choice.label);
    close(root);
    carrier.dispatchEvent(new Event('change', { bubbles: true }));
    if (root.hasAttribute('data-navigate')) { window.location.href = choice.value; return; }
    if (root.hasAttribute('data-submit') && carrier.form) {
      if (carrier.form.requestSubmit) { carrier.form.requestSubmit(); } else { carrier.form.submit(); }
    }
  }

  function step(root, by, to) {
    var options = Array.prototype.slice.call(listOf(root).querySelectorAll('[role=option]'));
    if (!options.length) { return; }
    var at = options.indexOf(listOf(root).querySelector('.mt-active'));
    var next = to === 'first' ? 0 : to === 'last' ? options.length - 1
      : at === -1 ? (by > 0 ? 0 : options.length - 1) : Math.max(0, Math.min(options.length - 1, at + by));
    mark(root, options[next]);
  }

  document.addEventListener('input', function (event) {
    var root = rootOf(event.target);
    if (!root || event.target !== boxOf(root)) { return; }
    if (isFree(root)) { carrierOf(root).value = event.target.value; }
    open(root, event.target.value);
  });

  document.addEventListener('keydown', function (event) {
    var root = rootOf(event.target);
    if (!root || event.target !== boxOf(root)) { return; }
    var key = event.key, shown = isOpen(root);
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      event.preventDefault();
      if (!shown) { open(root, ''); if (!listOf(root).querySelector('.mt-active')) { step(root, key === 'ArrowDown' ? 1 : -1); } }
      else { step(root, key === 'ArrowDown' ? 1 : -1); }
    } else if (shown && (key === 'Home' || key === 'End')) {
      event.preventDefault();
      step(root, 0, key === 'Home' ? 'first' : 'last');
    } else if (shown && (key === 'PageDown' || key === 'PageUp')) {
      event.preventDefault();
      step(root, key === 'PageDown' ? 8 : -8);
    } else if (key === 'Enter') {
      var active = shown ? listOf(root).querySelector('.mt-active') : null;
      if (active) { event.preventDefault(); pick(root, active); }
      else if (shown) {
        // nothing marked: a box that takes any text sends what is typed, the others stay open
        if (isFree(root)) { close(root); } else { event.preventDefault(); }
      }
    } else if (key === 'Escape') {
      if (shown) { event.preventDefault(); event.stopPropagation(); close(root); settle(root); }
    }
  });

  // a press on the list must not take the focus out of the box: the click that follows picks
  document.addEventListener('mousedown', function (event) {
    var root = rootOf(event.target);
    if (root && (event.target.closest('.mt-picker-list') || event.target.closest('.mt-picker-open'))) { event.preventDefault(); }
  });

  document.addEventListener('mousemove', function (event) {
    var option = event.target.closest ? event.target.closest('.mt-picker [role=option]') : null;
    if (option && !option.classList.contains('mt-active')) { mark(rootOf(option), option); }
  });

  document.addEventListener('click', function (event) {
    var root = rootOf(event.target);
    if (!root) { return; }
    var option = event.target.closest('[role=option]');
    if (option) { pick(root, option); boxOf(root).focus(); return; }
    var box = boxOf(root);
    if (event.target.closest('.mt-picker-open')) {
      if (isOpen(root)) { close(root); settle(root); } else { box.focus(); box.select(); open(root, ''); }
    } else if (event.target === box && !isOpen(root)) {
      // the whole list, and what is in the box marked so that typing replaces it (marked once more after
      // the click is over: a click on text that was marked before puts the caret there instead)
      if (!isFree(root)) { box.select(); setTimeout(function () { if (isOpen(root)) { box.select(); } }, 0); }
      open(root, isFree(root) ? box.value : '');
    }
  });

  document.addEventListener('focusout', function (event) {
    var root = rootOf(event.target);
    if (!root || (event.relatedTarget && root.contains(event.relatedTarget))) { return; }
    if (isOpen(root)) { close(root); }
    settle(root);
  });
})();
""" % SHOWN_AT_ONCE


def _e(text) -> str:
    return _html.escape("" if text is None else str(text), quote=True)


def _json(groups) -> str:
    """The choices as the script reads them: [[group title, [[value, shown], ...]], ...]. Safe inside a
    <script> block: no text of a choice can end the block or start a tag."""
    data = [[str(title or ""), [[str(value), str(shown)] for value, shown in choices]] for title, choices in groups]
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def choices_html(element_id: str, groups) -> str:
    """Choices many boxes of one page share (picker_html(source=element_id)): written into the page once."""
    return f"<script type='application/json' id='{_e(element_id)}'>{_json(groups)}</script>"


def picker_html(name: str, box_id: str, groups=None, value: str = "", shown: str | None = None, *,
                source: str = "", carrier_id: str = "", carrier_attrs: str = "", placeholder: str = "",
                describedby: str = "", label: str = "", free: bool = False, submit: bool = False,
                navigate: bool = False) -> str:
    """One box.

    name: the field's name in the form (what a <select> would have had); "" for a box outside a form.
    box_id: the id of the visible text box - what a <label for=...> points at.
    groups: [(group title or "", [(value, how it is shown)])], or source: the id of a choices_html() block.
    value: what is set now; shown: how it reads in the box (worked out from groups when not given).
    carrier_id / carrier_attrs: an id and further attributes for the hidden input that carries the value.
    label: an aria-label, for a box with no <label> of its own.
    free: any text may be sent, not only a choice (the hidden input follows what is typed).
    submit: picking a choice sends the form. navigate: picking a choice opens it (the values are addresses).
    """
    groups = list(groups or [])
    value = str(value or "")
    if shown is None:
        shown = next((label_ for _, choices in groups for v, label_ in choices if str(v) == value), value)
    flags = "".join(f" data-{flag}" for flag, on in (("free", free), ("submit", submit), ("navigate", navigate)) if on)
    if source:
        flags += f" data-source='{_e(source)}'"
    data = "" if source else f"<script type='application/json' class='mt-picker-data'>{_json(groups)}</script>"
    carrier = (f"<input type='hidden'{f' name={chr(39)}{_e(name)}{chr(39)}' if name else ''} value='{_e(value)}'"
               f"{f' id={chr(39)}{_e(carrier_id)}{chr(39)}' if carrier_id else ''}"
               f"{' ' + carrier_attrs if carrier_attrs else ''}>")
    extra = ""
    if placeholder:
        extra += f" placeholder='{_e(placeholder)}'"
    if describedby:
        extra += f" aria-describedby='{_e(describedby)}'"
    if label:
        extra += f" aria-label='{_e(label)}'"
    return (f"<div class='mt-picker'{flags}>{carrier}"
            f"<input type='text' class='mt-picker-box' id='{_e(box_id)}' role='combobox' aria-autocomplete='list' "
            f"aria-haspopup='listbox' aria-expanded='false' aria-controls='{_e(box_id)}-list' autocomplete='off' "
            f"spellcheck='false' value='{_e(shown)}' data-shown='{_e(shown)}'{extra}>"
            "<button type='button' class='mt-picker-open' tabindex='-1' aria-label='Show the list'></button>"
            f"<div class='mt-picker-list' id='{_e(box_id)}-list' role='listbox' aria-label='Choices' hidden></div>{data}</div>")
