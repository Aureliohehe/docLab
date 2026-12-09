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

export const noteMarkdown = math(new MarkdownIt({ html: false }).disable('image'))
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
