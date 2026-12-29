import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor/editor";
import "monaco-editor/features/register.all";
import "monaco-editor/languages/definitions/cpp/register"; // colors for C++, no other language
import EditorWorker from "monaco-editor/editor/editor.worker?worker";
import { useEffect, useState } from "react";
import type { CompilerError } from "./recording";

// Without these two lines, the package would load the editor from another website.
self.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });

type Props = {
  code: string;
  onChange: (code: string) => void;
  currentLine: number | null; // runs next in the replay
  crashed: boolean; // the program ended at the current line
  errors: CompilerError[];
};

/** The code editor of VS Code. It is large, so it is loaded only when somebody opens this page. */
export default function CodeEditor({ code, onChange, currentLine, crashed, errors }: Props) {
  const [editor, setEditor] = useState<monaco.editor.IStandaloneCodeEditor | null>(null);

  // Highlight the current line.
  useEffect(() => {
    const lines = editor?.getModel()?.getLineCount() ?? 0;
    if (!editor || currentLine === null || currentLine > lines) return;
    const highlight = editor.createDecorationsCollection([
      {
        range: new monaco.Range(currentLine, 1, currentLine, 1),
        options: { isWholeLine: true, className: crashed ? "replay-crash" : "replay-line" },
      },
    ]);
    editor.revealLineInCenterIfOutsideViewport(currentLine);
    return () => highlight.clear();
  }, [editor, currentLine, crashed]);

  // Underline what the compiler complained about.
  useEffect(() => {
    const model = editor?.getModel();
    if (!model) return;
    const markers = errors
      .filter((error) => error.line <= model.getLineCount())
      .map((error) => ({
        severity: monaco.MarkerSeverity.Error,
        message: error.message,
        startLineNumber: error.line,
        startColumn: error.column,
        endLineNumber: error.line,
        endColumn: model.getLineMaxColumn(error.line),
      }));
    monaco.editor.setModelMarkers(model, "compiler", markers);
  }, [editor, errors]);

  return (
    <Editor
      height="100%"
      language="cpp"
      value={code}
      onChange={(value) => onChange(value ?? "")}
      onMount={setEditor}
      loading="Loading the editor…"
      options={{
        ariaLabel: "C++ code",
        automaticLayout: true, // follow the size of the page
        fontSize: 14,
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        // Otherwise the page cannot be scrolled while the mouse is over the editor.
        scrollbar: { alwaysConsumeMouseWheel: false },
      }}
    />
  );
}
