import Editor from "@monaco-editor/react";

interface PythonCodeEditorProps {
  value: string;
  onChange: (value: string) => void;
}

const editorOptions = {
  automaticLayout: true,
  ariaLabel: "Python solution editor",
  accessibilitySupport: "on" as const,
  fontFamily: "'SFMono-Regular', Consolas, 'Liberation Mono', monospace",
  fontSize: 13,
  lineHeight: 21,
  lineNumbers: "on" as const,
  minimap: { enabled: false },
  scrollBeyondLastLine: false,
  tabSize: 4,
  insertSpaces: true,
  wordWrap: "on" as const,
  padding: { top: 14, bottom: 14 },
};

/** Controlled Monaco editor configured for Python source. */
export function PythonCodeEditor({ value, onChange }: PythonCodeEditorProps) {
  return (
    <div className="code-editor-frame">
      <Editor
        language="python"
        theme="vs-dark"
        value={value}
        onChange={(nextValue) => onChange(nextValue ?? "")}
        options={editorOptions}
        loading={
          <div className="code-editor-loading" role="status">
            Preparing Python editor…
          </div>
        }
      />
    </div>
  );
}
