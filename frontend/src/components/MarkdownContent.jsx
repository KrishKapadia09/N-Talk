import { useEffect, useState, useRef, Component } from 'react'
import { Copy, Check, ChevronDown, ChevronUp } from 'lucide-react'
import './MarkdownContent.css'

const COLLAPSE_LINE_THRESHOLD = 20

// Short codes -> proper display names, same as GPT/Claude code headers.
const LANGUAGE_LABELS = {
  js: 'JavaScript', jsx: 'JSX', ts: 'TypeScript', tsx: 'TSX',
  py: 'Python', python: 'Python', rb: 'Ruby', go: 'Go', rs: 'Rust',
  java: 'Java', kt: 'Kotlin', c: 'C', cpp: 'C++', cs: 'C#',
  php: 'PHP', swift: 'Swift', sh: 'Shell', bash: 'Bash', zsh: 'Zsh',
  sql: 'SQL', html: 'HTML', css: 'CSS', scss: 'SCSS', json: 'JSON',
  yaml: 'YAML', yml: 'YAML', md: 'Markdown', xml: 'XML',
  dockerfile: 'Dockerfile', diff: 'Diff', text: 'Plain Text', txt: 'Plain Text',
}

function langLabel(lang) {
  if (!lang) return 'Text'
  return LANGUAGE_LABELS[lang.toLowerCase()] || lang
}

// LLM output is frequently "almost markdown" — missing a space after a list
// marker, a heading hash, or a blockquote arrow. CommonMark treats those as
// plain text rather than structure, so the intended list/heading/quote never
// forms and single newlines between the lines collapse into spaces (soft
// breaks), producing one run-on paragraph. We patch the common cases here.
//
// Everything runs on text OUTSIDE fenced code blocks only — a `-flag` in a
// shell example or a `#comment` in Python must not be touched.
function normalizeMarkdown(raw) {
  if (typeof raw !== 'string') return ''

  const fences = []
  const withPlaceholders = raw.replace(/```[\s\S]*?```/g, (match) => {
    fences.push(match)
    return `\u0000FENCE${fences.length - 1}\u0000`
  })

  const normalized = withPlaceholders
    // "** word **" / "**word **" — a space touching the ** marker breaks
    // CommonMark's emphasis rule, so it prints literal asterisks.
    .replace(/\*\*\s+([^*]*?)\s*\*\*/g, '**$1**')
    .replace(/\*\*([^*]*?)\s+\*\*/g, '**$1**')
    // "---Heading text" isn't a real markdown rule (a thematic break needs
    // the WHOLE line to be dashes) — it's just dashes used as a divider.
    .replace(/^-{2,}(?=[^\s-])/gm, '')
    // "-Label" (dash glued to the word) isn't valid bullet syntax.
    .replace(/^-(?=[^\s-])/gm, '- ')
    // "1.Label" — ordered list marker needs a space too.
    .replace(/^(\d+)\.(?=[^\s.])/gm, '$1. ')
    // "##Heading" — needs a space after the hashes.
    .replace(/^(#{1,6})(?=[^\s#])/gm, '$1 ')
    // ">Quote" — blockquote marker needs a space.
    .replace(/^>(?=[^\s>])/gm, '> ')
    // "Label:-First item" — the first bullet in a list sometimes gets
    // glued straight onto the intro line's colon with no line break at
    // all (later items in the same list are usually fine). Split it onto
    // its own line so it becomes a real list item too.
    .replace(/:[ \t]*-(?=[^\s-])/g, ':\n- ')

  return normalized.replace(/\u0000FENCE(\d+)\u0000/g, (_, i) => fences[Number(i)])
}

function CodeBlock({ language, value }) {
  const [copied, setCopied] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const lineCount = value.split('\n').length
  const isLong = lineCount > COLLAPSE_LINE_THRESHOLD

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // Clipboard API can fail (no permission, insecure context) — fail quiet.
    }
  }

  return (
    <div className="md-code-block">
      <div className="md-code-header">
        <span className="md-code-lang">{langLabel(language)}</span>
        <button className={`md-code-copy ${copied ? 'md-code-copied' : ''}`} onClick={copy}>
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className={`md-code-pre ${isLong && !expanded ? 'md-code-collapsed' : ''}`}>
        <code>{value}</code>
      </pre>
      {isLong && (
        <button className="md-code-expand" onClick={() => setExpanded(e => !e)}>
          {expanded ? <><ChevronUp size={13} /> Collapse</> : <><ChevronDown size={13} /> Show {lineCount - COLLAPSE_LINE_THRESHOLD} more lines</>}
        </button>
      )}
    </div>
  )
}

function MermaidBlock({ code }) {
  const ref = useRef(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let mounted = true
    const render = async () => {
      try {
        let mermaid
        try {
          const mod = await import('mermaid')
          mermaid = mod.default
        } catch (importErr) {
          // Mermaid not available, show code instead
          if (mounted) setError('Diagram renderer unavailable')
          return
        }

        // securityLevel explicit, not left to mermaid's default: 'loose'
        // permits click-handler directives in diagram source that execute
        // arbitrary JS, and diagram source here isn't hand-authored — it
        // comes from LLM output, which can itself be steered by RAG
        // document content or SQL results echoed back into the prompt.
        // 'strict' sanitizes tags/attrs and disables that.
        mermaid.initialize({ startOnLoad: false, theme: 'neutral', securityLevel: 'strict' })
        const id = `mermaid-${Math.random().toString(36).slice(2)}`
        const { svg } = await mermaid.render(id, code)
        if (mounted && ref.current) ref.current.innerHTML = svg
      } catch (e) {
        if (mounted) setError('Diagram could not be rendered')
      }
    }
    render()
    return () => { mounted = false }
  }, [code])

  if (error) return <pre className="md-code-pre">{code}</pre>
  return <div className="md-mermaid" ref={ref} />
}

// A single malformed message (unbalanced fence, plugin edge case, etc.)
// should never take down the whole chat. Catch it and fall back to plain
// text instead of a blank/crashed message bubble.
class MarkdownErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch(error) {
    console.error('MarkdownContent failed to render, showing plain text instead:', error)
  }

  componentDidUpdate(prevProps) {
    if (this.state.hasError && prevProps.fallbackText !== this.props.fallbackText) {
      this.setState({ hasError: false })
    }
  }

  render() {
    if (this.state.hasError) {
      return <p className="md-fallback">{this.props.fallbackText}</p>
    }
    return this.props.children
  }
}

export default function MarkdownContent({ text }) {
  const [Markdown, setMarkdown] = useState(null)
  const [remarkGfm, setRemarkGfm] = useState(null)

  const safeText = typeof text === 'string' ? text : ''
  const cleanedText = normalizeMarkdown(safeText)

  useEffect(() => {
    let mounted = true
    Promise.all([import('react-markdown'), import('remark-gfm')]).then(
      ([{ default: ReactMarkdown }, { default: plugin }]) => {
        if (!mounted) return
        setMarkdown(() => ReactMarkdown)
        setRemarkGfm(() => plugin)
      }
    )
    return () => { mounted = false }
  }, [])

  if (!safeText) return null

  if (!Markdown || !remarkGfm) {
    return <p className="md-fallback">{cleanedText}</p>
  }

  return (
    <div className="md-content">
      <MarkdownErrorBoundary fallbackText={cleanedText}>
        <Markdown
          remarkPlugins={[remarkGfm]}
          components={{
            code({ inline, className, children, ...props }) {
              const match = /language-(\w+)/.exec(className || '')
              const value = String(children).replace(/\n$/, '')

              // A fenced block with no language tag and no line break is
              // almost always the model wrapping one short term (e.g.
              // ```print```) in triple backticks instead of a single
              // inline backtick (`print`). Rendering that as a full block
              // — header bar, language badge, copy button — for a 5-char
              // word shreds the sentence it belongs to into fragments.
              // Treat it as inline code instead.
              const isTinyFakeBlock = !inline && !match && !value.includes('\n') && value.length <= 60

              if (inline || isTinyFakeBlock) {
                return <code className="md-inline-code" {...props}>{children}</code>
              }
              if (match?.[1] === 'mermaid') {
                return <MermaidBlock code={value} />
              }
              return <CodeBlock language={match?.[1]} value={value} />
            },
            table({ children }) {
              return <div className="md-table-wrap"><table className="md-table">{children}</table></div>
            },
            a({ href, children, ...props }) {
              // React does not sanitize href schemes — a javascript: URI
              // here would execute on click. href comes from LLM output,
              // not a trusted author, so block script-executing schemes
              // explicitly instead of relying on the browser.
              const isSafeScheme = !href || /^(https?:|mailto:|tel:|#|\/)/i.test(href.trim())
              const isExternal = /^https?:\/\//i.test(href || '')
              return (
                <a
                  href={isSafeScheme ? href : undefined}
                  className="md-link"
                  {...(isExternal ? { target: '_blank', rel: 'noopener noreferrer' } : {})}
                  {...props}
                >
                  {children}
                </a>
              )
            },
            img({ src, alt, ...props }) {
              // Same class of issue as the link handler above — only allow
              // schemes that can't execute script.
              const isSafeSrc = !src || /^(https?:|data:image\/)/i.test(src.trim())
              return (
                <img
                  src={isSafeSrc ? src : undefined}
                  alt={alt || ''}
                  loading="lazy"
                  className="md-img"
                  onError={(e) => { e.currentTarget.style.display = 'none' }}
                  {...props}
                />
              )
            },
          }}
        >
          {cleanedText}
        </Markdown>
      </MarkdownErrorBoundary>
    </div>
  )
}
