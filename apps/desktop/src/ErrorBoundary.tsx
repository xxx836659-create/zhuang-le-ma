import { Component, type ErrorInfo, type ReactNode } from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

type ErrorBoundaryProps = { children: ReactNode };
type ErrorBoundaryState = { message: string };

export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { message: '' };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return { message: error instanceof Error ? error.message : '桌面页面遇到了未知错误' };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error('桌面页面渲染失败', error, info.componentStack);
  }

  render() {
    if (this.state.message) {
      return <main className="renderer-error"><div><AlertTriangle size={34} /><h1>页面出了点状况</h1><p>{this.state.message}</p><button onClick={() => window.location.reload()}><RotateCcw size={17} />重新加载页面</button></div></main>;
    }
    return this.props.children;
  }
}
