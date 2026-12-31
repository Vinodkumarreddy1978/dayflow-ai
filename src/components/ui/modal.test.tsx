// @vitest-environment jsdom

/**
 * The modal's focus behaviour, which is the part of it that cannot be checked by
 * reading the code.
 *
 * Driven through `react-dom/client` and React's own `act` rather than a testing
 * library, because the repository had no DOM test setup at all and a component
 * this size does not justify introducing one. `jsdom` is the only dependency it
 * adds, and the only other change is the test glob, which now admits `.tsx`.
 */

import { act, useState, type ChangeEvent, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { Modal } from "./modal";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

beforeAll(() => {
  // jsdom performs no layout, so every element reports `offsetParent` as null
  // and the modal would judge nothing to be on screen. Being attached to the
  // document is the closest stand-in for the distinction it is drawing.
  Object.defineProperty(HTMLElement.prototype, "offsetParent", {
    configurable: true,
    get(this: HTMLElement) {
      return this.isConnected ? (this.parentElement ?? document.body) : null;
    },
  });
});

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  document.body.innerHTML = "";
  document.body.style.overflow = "";
});

/** Lets the deferred focus in the open effect run. */
async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

const noop = () => {};

/**
 * The delete dialog's shape: the export control DF-PRV-023 puts above the
 * confirmation field, then the field itself. That order is the whole reason the
 * reported symptom looked the way it did.
 */
function Body() {
  return (
    <>
      <button type="button" data-name="export">
        Download my data
      </button>
      <input data-name="phrase" readOnly />
    </>
  );
}

function dialog(options: { open?: boolean; onClose?: () => void; children?: ReactNode }) {
  return (
    <Modal
      open={options.open ?? true}
      onClose={options.onClose ?? noop}
      title="Delete your account"
    >
      {options.children ?? <Body />}
    </Modal>
  );
}

function find(name: string): HTMLElement {
  const element = document.querySelector<HTMLElement>(`[data-name="${name}"]`);
  if (!element) throw new Error(`No element named ${name} in the dialog`);
  return element;
}

/**
 * A dialog that redeclares its close handler on every render and re-renders on
 * every keystroke, which is exactly what `delete-account-dialog.tsx` does.
 */
function TypingDialog({ onClose }: { onClose: () => void }) {
  const [value, setValue] = useState("");

  function close() {
    onClose();
  }

  return (
    <Modal open onClose={close} title="Delete your account">
      <button type="button" data-name="export">
        Download my data
      </button>
      <input
        data-name="phrase"
        value={value}
        onChange={(event: ChangeEvent<HTMLInputElement>) => setValue(event.target.value)}
      />
    </Modal>
  );
}

/**
 * Types into a controlled input the way a browser does: one character at a
 * time, into whatever holds focus, with time passing in between. All three
 * matter. A keystroke reaches the focused element and nothing else, so once
 * focus has been taken the rest of the phrase goes nowhere; and the focus the
 * modal schedules is deferred a tick, which is a tick the user always gives it.
 */
async function typeInto(input: HTMLInputElement, text: string) {
  const setValue = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )?.set;

  for (const character of text) {
    if (document.activeElement !== input) return;

    await act(async () => {
      setValue?.call(input, input.value + character);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await settle();
  }
}

describe("focus on open", () => {
  it("lands on the first control rather than the panel", async () => {
    await act(async () => root.render(dialog({})));
    await settle();

    expect(document.activeElement).toBe(find("export"));
  });

  it("falls back to the panel when the dialog has no controls", async () => {
    await act(async () => root.render(dialog({ children: <p>Read only</p> })));
    await settle();

    expect((document.activeElement as HTMLElement).getAttribute("role")).toBe("dialog");
  });
});

describe("focus while the dialog is open", () => {
  it("stays put when the dialog re-renders with a new onClose identity", async () => {
    // The regression. Every caller in this codebase passes an inline arrow or a
    // function declared in its own body, so a re-render hands the modal a
    // callback it has not seen before. That used to re-run the effect that
    // focuses the first control.
    await act(async () => root.render(dialog({ onClose: () => {} })));
    await settle();

    const phrase = find("phrase");
    phrase.focus();

    await act(async () => root.render(dialog({ onClose: () => {} })));
    await settle();

    expect(document.activeElement).toBe(phrase);
  });

  it("lets the confirmation phrase be typed in one go", async () => {
    // The reported symptom: focus jumped to the export control after each
    // letter, so the phrase could never be completed and the account could
    // never be deleted.
    await act(async () => root.render(<TypingDialog onClose={noop} />));
    await settle();

    const phrase = find("phrase") as HTMLInputElement;
    phrase.focus();

    await typeInto(phrase, "delete my account");

    expect(phrase.value).toBe("delete my account");
    expect(document.activeElement).toBe(phrase);
  });

  it("does not move focus when the dialog re-renders with new children", async () => {
    await act(async () => root.render(dialog({})));
    await settle();

    const phrase = find("phrase");
    phrase.focus();

    await act(async () =>
      root.render(
        dialog({
          children: (
            <>
              <Body />
              <p>More</p>
            </>
          ),
        }),
      ),
    );
    await settle();

    expect(document.activeElement).toBe(phrase);
  });
});

describe("focus on close", () => {
  it("returns to whatever opened the dialog", async () => {
    // DF-A11Y-024.
    const trigger = document.createElement("button");
    document.body.append(trigger);
    trigger.focus();

    await act(async () => root.render(dialog({})));
    await settle();
    expect(document.activeElement).toBe(find("export"));

    await act(async () => root.render(dialog({ open: false })));

    expect(document.activeElement).toBe(trigger);
  });

  it("returns to the trigger when the dialog unmounts instead", async () => {
    // Both settings cards render their dialog behind `{open && ...}`, so
    // closing one unmounts it rather than passing `open={false}`.
    const trigger = document.createElement("button");
    document.body.append(trigger);
    trigger.focus();

    await act(async () => root.render(dialog({})));
    await settle();

    await act(async () => root.unmount());

    expect(document.activeElement).toBe(trigger);
  });
});

describe("escape", () => {
  it("closes with the handler the modal was last given", async () => {
    // The handler is read from a ref rather than closed over. If it were stale,
    // Escape would call whichever callback the first render happened to pass.
    const first = vi.fn();
    const latest = vi.fn();

    await act(async () => root.render(dialog({ onClose: first })));
    await settle();
    await act(async () => root.render(dialog({ onClose: latest })));

    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });

    expect(first).not.toHaveBeenCalled();
    expect(latest).toHaveBeenCalledTimes(1);
  });

  it("stops listening once the dialog is closed", async () => {
    const onClose = vi.fn();

    await act(async () => root.render(dialog({ onClose })));
    await settle();
    await act(async () => root.unmount());

    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });

    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("the focus trap", () => {
  it("wraps from the last control back to the first", async () => {
    // DF-A11Y-023. Without this, Tab walks out of the dialog into the page
    // behind it and the user is stranded.
    await act(async () => root.render(dialog({})));
    await settle();

    find("phrase").focus();
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab" }));
    });

    expect(document.activeElement).toBe(find("export"));
  });

  it("wraps backwards from the first control to the last", async () => {
    await act(async () => root.render(dialog({})));
    await settle();

    find("export").focus();
    await act(async () => {
      document.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Tab", shiftKey: true }),
      );
    });

    expect(document.activeElement).toBe(find("phrase"));
  });

  it("leaves disabled controls out of the cycle", async () => {
    // The delete dialog's confirm button is disabled until the phrase matches.
    // Treating it as the last element would send Tab somewhere unreachable.
    await act(async () =>
      root.render(
        dialog({
          children: (
            <>
              <Body />
              <button type="button" disabled>
                Delete permanently
              </button>
            </>
          ),
        }),
      ),
    );
    await settle();

    find("phrase").focus();
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab" }));
    });

    expect(document.activeElement).toBe(find("export"));
  });
});

describe("the scroll lock", () => {
  it("holds the page still while open and releases it on close", async () => {
    await act(async () => root.render(dialog({})));
    expect(document.body.style.overflow).toBe("hidden");

    await act(async () => root.unmount());
    expect(document.body.style.overflow).toBe("");
  });

  it("survives a re-render", async () => {
    await act(async () => root.render(dialog({})));
    await act(async () => root.render(dialog({})));

    expect(document.body.style.overflow).toBe("hidden");
  });
});
