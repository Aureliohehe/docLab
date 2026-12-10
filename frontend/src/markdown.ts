import MarkdownIt from 'markdown-it'
import katex from 'katex'
import 'katex/dist/katex.min.css'
import type { Evidence } from './api'

const citationStart = ':'
const citationEnd = '\uE001'
const citationPattern = /^:\uE000(\d+)\uE001/
const assistantMarkup = new MarkdownIt({ html: false, breaks: true }).disable(['image', 'link', 'autolink'])

function math(markdown: ReturnType<typeof MarkdownIt>) {
  markdown.inline.ruler.before('escape', 'math', (state, silent) => {
    if (state.src[state.pos] !== '$') return false
    const display = state.src[state.pos + 1] === '$'
    const start = state.pos + (display ? 2 : 1)
    const end = state.src.indexOf(display ? '$$' : '$', start)
    if (end < 0 || end >= state.posMax) return false
    const expression = state.src.slice(start, end)
    if (!expression.trim() || expression.length > 1000 || !display && (/^\s|\s$/.test(expression) || /\d/.test(state.src[end + 1] || ''))) return false
    if (!silent) {
      const token = state.push('math', '', 0)
      token.content = expression
      token.meta = { display }
    }
    state.pos = end + (display ? 2 : 1)
    return true
  })
  markdown.renderer.rules.math = (tokens, index) => {
    const token = tokens[index]
    return katex.renderToString(token.content, {
      displayMode: token.meta?.display === true, throwOnError: false, trust: false, maxExpand: 100, maxSize: 12,
    })
  }
  return markdown
}

export const noteMarkdown = math(new MarkdownIt({ html: false }))
const imageRenderer = noteMarkdown.renderer.rules.image!
noteMarkdown.renderer.rules.image = (tokens, index, options, env, self) => {
  const token = tokens[index]
  const src = String(token.attrGet('src') ?? '')
  if (/^\/api\/artifacts\/[a-f0-9]{32}\/file\?download=false$/.test(src)
    || /^data:image\/(?:png|jpeg|gif|webp);base64,[a-z0-9+/=]+$/i.test(src)) {
    token.attrSet('loading', 'lazy')
    return imageRenderer(tokens, index, options, env, self)
  }
  return noteMarkdown.utils.escapeHtml(self.renderInlineAsText(token.children || [], options, env) || '图片')
}
noteMarkdown.core.ruler.after('inline', 'note_checklists', ({ tokens }) => {
  for (const [index, token] of tokens.entries()) {
    const first = token.children?.[0]
    if (tokens[index - 2]?.type !== 'list_item_open' || first?.type !== 'text') continue
    const match = /^\[([ xX])\]\s/.exec(first.content)
    if (!match) continue
    first.content = (match[1] === ' ' ? '☐ ' : '☑ ') + first.content.slice(match[0].length)
  }
})
math(assistantMarkup)
assistantMarkup.inline.ruler.before('text', 'citation', (state, silent) => {
  if (state.src[state.pos] !== citationStart) return false
  const match = citationPattern.exec(state.src.slice(state.pos))
  if (!match) return false
  if (!silent) state.push('citation', '', 0).content = match[1]
  state.pos += match[0].length
  return true
})
assistantMarkup.renderer.rules.citation = (tokens, idx, _options, env) => {
  const index = Number(tokens[idx].content)
  const part = (env?.parts as Array<string | Evidence> | undefined)?.[index]
  if (!part || typeof part === 'string') return ''
  const source = assistantMarkup.utils.escapeHtml(part.id)
  return `<button type="button" class="inline-citation" data-citation="${index}" aria-label="查看引用 ${source}，第 ${part.page_number} 页">${source}</button>`
}

export function renderAnswer(parts: Array<string | Evidence>) {
  const input = parts.map((part, index) => typeof part === 'string'
    ? part.replace(/[\uE000\uE001]/g, '')
    : `${citationStart}\uE000${index}${citationEnd}`).join('')
  return assistantMarkup.render(input, { parts })
}

export function noteBlocks(source: string, offset = 0) {
  const starts = [0]
  for (const line of source.matchAll(/\n/g)) starts.push(line.index + 1)
  const env = {}
  const tokens = noteMarkdown.parse(source, env)
  return tokens.flatMap((token, index) => {
    if (token.level !== 0 || !token.map || token.hidden || token.nesting < 0) return []
    const [first, last] = token.map
    const start = starts[first]
    let end = starts[last] ?? source.length
    if (source[end - 1] === '\n') end--
    const closing = token.nesting === 1 ? tokens.findIndex((entry, i) => i > index && entry.level === 0 && entry.nesting === -1) : index
    return [{ start: offset + start, end: offset + end, html: noteMarkdown.renderer.render(tokens.slice(index, closing + 1), noteMarkdown.options, env) }]
  })
}
