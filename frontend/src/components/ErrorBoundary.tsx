import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle, RotateCw } from "lucide-react";
import { useI18n } from "../i18n";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
}

function ErrorFallback({
  error,
  onReset,
}: {
  error: Error | null;
  onReset: () => void;
}) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);

  return (
    <div
      role="alert"
      className="min-h-[45vh] flex items-center justify-center p-4"
    >
      <div className="max-w-lg w-full rounded-sm border border-[#f3c6c2] bg-white p-6 shadow-xs space-y-4">
        <div className="flex items-start gap-3">
          <AlertTriangle
            className="h-5 w-5 text-[#b42318] shrink-0 mt-0.5"
            aria-hidden="true"
          />
          <div className="space-y-1 min-w-0">
            <h2 className="font-editorial text-lg text-[#051c2c]">
              {tr("Something went wrong", "页面渲染出现异常")}
            </h2>
            <p className="text-xs text-[#486581]">
              {tr(
                "An unexpected error occurred while rendering this view. You can retry or reload the page.",
                "渲染当前视图时发生意外错误，您可以重试或刷新页面。"
              )}
            </p>
          </div>
        </div>
        {error?.message && (
          <pre className="code-mono text-[11px] text-[#b42318] bg-[#fef3f2] border border-[#f3c6c2] rounded-sm px-3 py-2 overflow-x-auto whitespace-pre-wrap break-words">
            {error.message}
          </pre>
        )}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#132a42]"
          >
            <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
            {tr("Try again", "重试")}
          </button>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3.5 py-2 text-xs font-medium text-[#132a42] hover:bg-[#f7f8fa]"
          >
            {tr("Reload page", "刷新页面")}
          </button>
        </div>
      </div>
    </div>
  );
}

export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { hasError: false, error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("ErrorBoundary caught render error:", error, info);
  }

  private handleReset = () => {
    this.setState({ hasError: false, error: null });
  };

  render() {
    if (this.state.hasError) {
      return (
        <ErrorFallback error={this.state.error} onReset={this.handleReset} />
      );
    }
    return this.props.children;
  }
}
