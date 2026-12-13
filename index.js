import * as fs from 'node:fs'
import * as fsp from 'node:fs/promises'
import { join, dirname, extname, basename, isAbsolute } from 'node:path'
import { homedir } from 'node:os'
import { fileURLToPath } from 'node:url'
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'

export const name = 'score-studio'
export const inject = ['tools']

const ROUTE_PREFIX = '/score/api'
const ENGINE_DIR = join(dirname(fileURLToPath(import.meta.url)), 'engine')
const MAX_BODY = 60 * 1024 * 1024
const RECOGNIZE_TIMEOUT = 15 * 60 * 1000

/* ------------------------------------------------------------------ utils */

function serviceOf(ctx, serviceName) {
  try {
    return ctx.get(serviceName)
  } catch {
    return undefined
  }
}

function text(value) {
  return [{ type: 'text', text: value }]
}

function errorMessage(error) {
  if (!error) return '未知错误'
  if (typeof error === 'string') return error
  return error.message || String(error)
}

function mimeOf(file) {
  const ext = extname(file || '').toLowerCase()
  if (ext === '.png') return 'image/png'
  if (ext === '.jpg' || ext === '.jpeg') return 'image/jpeg'
  if (ext === '.pdf') return 'application/pdf'
  if (ext === '.xml' || ext === '.musicxml') return 'application/xml; charset=utf-8'
  if (ext === '.mid' || ext === '.midi') return 'audio/midi'
  if (ext === '.mp3') return 'audio/mpeg'
  if (ext === '.wav') return 'audio/wav'
  if (ext === '.json') return 'application/json; charset=utf-8'
  return 'application/octet-stream'
}

async function readBody(req, limit = MAX_BODY) {
  const chunks = []
  let size = 0
  for await (const chunk of req) {
    size += chunk.length
    if (size > limit) throw new Error('文件超过 ' + Math.round(limit / 1024 / 1024) + 'MB 限制')
    chunks.push(chunk)
  }
  return Buffer.concat(chunks)
}

function sendJson(res, status, value) {
  const body = JSON.stringify(value)
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': String(Buffer.byteLength(body)),
    'cache-control': 'no-store',
  })
  res.end(body)
}

function isLoopbackRequest(req) {
  const host = String((req && req.headers && req.headers.host) || '').toLowerCase()
  const address = String((req && req.socket && req.socket.remoteAddress) || '')
  const hostOk = /^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/.test(host)
  const peerOk = address === '' || address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1'
  return hostOk && peerOk
}

function trustRejection(ctx, req) {
  const connection = serviceOf(ctx, 'connection')
  if (connection && typeof connection.requestRejection === 'function') {
    try {
      const code = connection.requestRejection(req)
      return code === undefined ? 0 : (typeof code === 'number' ? code : 403)
    } catch {
      return 403
    }
  }
  return isLoopbackRequest(req) ? 0 : 403
}

function findPython(config) {
  const candidates = []
  if (config && typeof config.pythonPath === 'string' && config.pythonPath.trim()) candidates.push(config.pythonPath.trim())
  if (process.env.DSH_PYTHON) candidates.push(process.env.DSH_PYTHON)
  candidates.push(join(homedir(), '.dsh', 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'python.exe'))
  candidates.push('python')
  for (const candidate of candidates) {
    if (candidate === 'python') return candidate
    try {
      if (fs.existsSync(candidate)) return candidate
    } catch {
      /* ignore */
    }
  }
  return 'python'
}

const SHARP_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

function spellMidi(midi) {
  const value = Math.max(0, Math.min(127, Math.round(midi)))
  const pc = value % 12
  const name = SHARP_NAMES[pc]
  const step = name[0]
  const alter = name.length > 1 ? 1 : 0
  const octave = Math.floor(value / 12) - 1
  return { midi: value, step, alter, octave }
}
function findFfmpeg(config) {
  const candidates = []
  if (config && typeof config.ffmpegPath === 'string' && config.ffmpegPath.trim()) candidates.push(config.ffmpegPath.trim())
  if (process.env.DSH_FFMPEG) candidates.push(process.env.DSH_FFMPEG)
  candidates.push(join(homedir(), '.dsh', 'profiles', 'desktop', 'node_modules', 'ffmpeg-static', 'ffmpeg.exe'))
  candidates.push('ffmpeg')
  for (const candidate of candidates) {
    if (candidate === 'ffmpeg') return candidate
    try {
      if (fs.existsSync(candidate)) return candidate
    } catch { /* ignore */ }
  }
  return null
}

function newWorkId() {
  return 'w' + Date.now().toString(36) + randomBytes(2).toString('hex')
}

/* ------------------------------------------------------------------ core */

function createStudio(ctx, config = {}) {
  const dataDir = config.dataDir
    ? (isAbsolute(config.dataDir) ? config.dataDir : join(process.cwd(), config.dataDir))
    : join(homedir(), '.dsh', 'dsh-score-studio')
  const worksDir = join(dataDir, 'works')
  const pythonPath = findPython(config)
  const ffmpegPath = findFfmpeg(config)
  const voiceProfiles = config && config.voiceProfiles && typeof config.voiceProfiles === 'object' ? config.voiceProfiles : {}
  const voiceEngineUrl = config && typeof config.voiceEngineUrl === 'string' && config.voiceEngineUrl.trim()
    ? config.voiceEngineUrl.trim() : 'http://127.0.0.1:9880'
  fs.mkdirSync(worksDir, { recursive: true })
  const jobs = new Map()

  function workDir(id) {
    if (!/^[a-z0-9]+$/i.test(id)) throw new Error('非法作品编号')
    return join(worksDir, id)
  }

  function metaPath(id) {
    return join(workDir(id), 'meta.json')
  }

  async function readMeta(id) {
    const raw = await fsp.readFile(metaPath(id), 'utf8')
    return JSON.parse(raw)
  }

  async function writeMeta(id, meta) {
    await fsp.writeFile(metaPath(id), JSON.stringify(meta, null, 2), 'utf8')
  }

  async function listWorks() {
    const entries = await fsp.readdir(worksDir, { withFileTypes: true })
    const works = []
    for (const entry of entries) {
      if (!entry.isDirectory()) continue
      try {
        const meta = await readMeta(entry.name)
        works.push(meta)
      } catch {
        /* incomplete work directory */
      }
    }
    works.sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt)))
    return works
  }

  function runPython(args, options = {}) {
    return new Promise((resolve, reject) => {
      const child = spawn(pythonPath, [join(ENGINE_DIR, 'cli.py'), ...args], {
        cwd: ENGINE_DIR,
        env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
        windowsHide: true,
      })
      let stdout = ''
      let stderr = ''
      const timer = setTimeout(() => {
        try { child.kill() } catch { /* ignore */ }
        reject(new Error('识别超时（超过 ' + Math.round(RECOGNIZE_TIMEOUT / 60000) + ' 分钟）'))
      }, options.timeout || RECOGNIZE_TIMEOUT)
      child.stdout.on('data', (chunk) => { stdout += chunk.toString('utf8') })
      child.stderr.on('data', (chunk) => { stderr += chunk.toString('utf8') })
      child.on('error', (error) => {
        clearTimeout(timer)
        reject(new Error('无法启动 Python 引擎：' + errorMessage(error)))
      })
      child.on('close', (code) => {
        clearTimeout(timer)
        const line = stdout.trim().split(/\r?\n/).filter(Boolean).pop() || ''
        try {
          const parsed = JSON.parse(line)
          if (code !== 0 || parsed.error) reject(new Error(parsed.error || stderr.slice(-800) || '识别失败'))
          else resolve(parsed)
        } catch {
          reject(new Error(stderr.slice(-1200) || stdout.slice(-800) || ('引擎退出码 ' + code)))
        }
      })
    })
  }

  async function importFile({ bytes, filename }) {
    const clean = basename(String(filename || 'score.pdf')).replace(/[\\/:*?"<>|]/g, '_')
    const ext = extname(clean).toLowerCase()
    if (!['.pdf', '.png', '.jpg', '.jpeg', '.webp'].includes(ext)) {
      throw new Error('只支持 PDF / PNG / JPG / JPEG / WEBP')
    }
    if (!bytes || !bytes.length) throw new Error('没有收到文件内容')
    const id = newWorkId()
    const dir = workDir(id)
    await fsp.mkdir(dir, { recursive: true })
    const source = join(dir, 'source' + ext)
    await fsp.writeFile(source, bytes)
    const meta = {
      id,
      title: clean.replace(/\.[^.]+$/, ''),
      filename: clean,
      source,
      createdAt: new Date().toISOString(),
      status: 'imported',
      pages: 0,
      engine: 'vector',
      elapsedSeconds: 0,
      stats: null,
      ensemble: null,
      warnings: 0,
      issues: 0,
      progress: null,
    }
    try {
      const info = await runPython(['info', '--input', source], { timeout: 60000 })
      meta.pages = info.pages || 0
      if (info.title) meta.title = info.title
    } catch {
      /* page count is filled after recognition */
    }
    await writeMeta(id, meta)
    return meta
  }

  async function recognize(id, options = {}) {
    const meta = await readMeta(id)
    if (!meta.source || !fs.existsSync(meta.source)) throw new Error('源文件不存在')
    if (meta.status === 'recognizing') throw new Error('这个作品正在识别中')
    meta.status = 'recognizing'
    meta.error = null
    meta.progress = { page: 0, total: meta.pages || 1, message: '准备识别' }
    await writeMeta(id, meta)
    const dir = workDir(id)
    const started = Date.now()
    try {
      const result = await runPython(['recognize', '--input', meta.source, '--outdir', dir])
      meta.status = 'ready'
      meta.engine = options.engine || 'vector'
      meta.pages = result.pages || meta.pages
      meta.title = result.title || meta.title
      meta.stats = result.stats || null
      meta.ensemble = result.ensemble || null
      meta.warnings = result.warnings || 0
      meta.issues = result.issues || 0
      meta.elapsedSeconds = result.elapsedSeconds || Math.round((Date.now() - started) / 100) / 10
      meta.progress = null
      await writeMeta(id, meta)
      return meta
    } catch (error) {
      meta.status = 'failed'
      meta.error = errorMessage(error)
      meta.progress = null
      await writeMeta(id, meta)
      throw error
    }
  }

  async function getScore(id) {
    const raw = await fsp.readFile(join(workDir(id), 'score.json'), 'utf8')
    return JSON.parse(raw)
  }

  async function writeScore(id, score) {
    const file = join(workDir(id), 'score.json')
    await fsp.writeFile(file + '.tmp', JSON.stringify(score, null, 1), 'utf8')
    await fsp.rename(file + '.tmp', file)
    const meta = await readMeta(id).catch(() => null)
    if (meta) {
      meta.stats = score.stats || meta.stats
      meta.ensemble = score.ensemble || meta.ensemble
      meta.issues = Array.isArray(score.issues) ? score.issues.length : meta.issues
      await writeMeta(id, meta)
    }
  }

  async function patchWork(id, ops) {
    const score = await getScore(id)
    const parts = new Map(score.parts.map((part) => [part.id, part]))
    const events = new Map(score.events.map((event) => [event.id, event]))
    for (const op of ops || []) {
      if (!op || typeof op !== 'object') continue
      if (op.op === 'part') {
        const part = parts.get(op.partId)
        if (!part) continue
        if (typeof op.patch?.name === 'string' && op.patch.name.trim()) {
          part.name = op.patch.name.trim().slice(0, 60)
          part.shortName = part.name.slice(0, 4)
        }
        if (typeof op.patch?.instrument === 'string') {
          part.instrument = op.patch.instrument
          if (op.patch.role) part.role = op.patch.role
        }
        if (typeof op.patch?.role === 'string') part.role = op.patch.role
        if (typeof op.patch?.volume === 'number') part.volume = Math.max(0, Math.min(1.5, op.patch.volume))
        if (typeof op.patch?.color === 'string') part.color = op.patch.color
      } else if (op.op === 'event') {
        const event = events.get(op.eventId)
        if (!event) continue
        if (typeof op.patch?.lyric === 'string') event.lyric = op.patch.lyric.slice(0, 80)
        if (typeof op.patch?.duration === 'number') {
          event.duration = Math.max(0.0625, Math.min(16, op.patch.duration))
        }
        if (Array.isArray(op.patch?.pitches)) {
          event.pitches = op.patch.pitches.slice(0, 12).map((pitch) => spellMidi(pitch.midi))
        }
      } else if (op.op === 'transpose') {
        const event = events.get(op.eventId)
        if (!event) continue
        const delta = Math.round(op.semitones || 0)
        event.pitches = (event.pitches || []).map((pitch) => spellMidi(pitch.midi + delta))
      } else if (op.op === 'delete-event') {
        const event = events.get(op.eventId)
        if (!event) continue
        score.events = score.events.filter((item) => item.id !== op.eventId)
        events.delete(op.eventId)
      } else if (op.op === 'measure-duration') {
        const measure = score.measures.find((item) => item.index === op.measure)
        if (!measure) continue
        if (Array.isArray(op.timeSignature) && op.timeSignature.length === 2) {
          measure.timeSignature = op.timeSignature
          measure.duration = (op.timeSignature[0] * 4) / op.timeSignature[1]
          // keep following measures aligned in time
          let cursor = measure.start
          for (const item of score.measures) {
            if (item.index < measure.index) continue
            item.start = cursor
            cursor += item.duration
          }
        }
      }
    }
    score.parts = score.parts.map((part) => {
      const pitches = score.events.filter((event) => event.partId === part.id && event.kind === 'note')
      return { ...part, noteCount: pitches.length }
    })
    score.stats = {
      ...(score.stats || {}),
      parts: score.parts.length,
      events: score.events.length,
      notes: score.events.reduce((sum, event) => sum + (event.pitches?.length || 0), 0),
      rests: score.events.filter((event) => event.kind === 'rest').length,
    }
    await writeScore(id, score)
    return score
  }

  async function exportWork(id, format, partSelector, voice, options) {
    const opts = options || {}
    const meta = await readMeta(id)
    if (meta.status !== 'ready') throw new Error('这个作品还没有识别完成')
    const dir = join(workDir(id), 'exports')
    await fsp.mkdir(dir, { recursive: true })
    const score = await getScore(id)
    let partName = ''
    if (partSelector) {
      const part = score.parts.find((item) => item.id === partSelector || item.name === partSelector ||
        item.role === partSelector || String(item.shortName) === partSelector || String(item.name).startsWith(partSelector))
      if (!part) throw new Error('找不到声部：' + partSelector)
      partName = '_' + String(part.name).replace(/[\\/:*?"<>|]/g, '_')
    }
    const safe = String(meta.title || 'score').replace(/[\\/:*?"<>|]/g, '_').slice(0, 60) + partName + (voice ? '_v' + voice : '')
    if (format === 'mp3' || format === 'wav') {
      const out = join(dir, safe + '.' + format)
      const args = ['render', '--score', join(workDir(id), 'score.json'), '--out', out]
      if (partSelector) args.push('--part', partSelector)
      if (voice) args.push('--voice', String(voice))
      if (opts.timbre) args.push('--timbre', String(opts.timbre))
      if (opts.tempo) args.push('--tempo', String(opts.tempo))
      if (opts.countIn) args.push('--count-in', String(opts.countIn))
      if (opts.double) args.push('--double')
      if (opts.metronome) args.push('--metronome')
      if (ffmpegPath) args.push('--ffmpeg', ffmpegPath)
      const result = await runPython(args, { timeout: 8 * 60 * 1000 })
      return { path: result.path, bytes: result.bytes, name: basename(result.path), format, seconds: result.seconds }
    }
    const extension = format === 'musicxml' ? 'musicxml' : format === 'midi' ? 'mid' : 'json'
    const out = join(dir, safe + '.' + extension)
    const args = ['export', '--score', join(workDir(id), 'score.json'), '--format', format, '--out', out]
    if (partSelector) args.push('--part', partSelector)
    if (voice) args.push('--voice', String(voice))
    const result = await runPython(args)
    return { path: result.path, bytes: result.bytes, name: basename(result.path), format }
  }

  async function singWork(id, partSelector, voice, options) {
    const meta = await readMeta(id)
    if (meta.status !== 'ready') throw new Error('这个作品还没有识别完成')
    const opts = options || {}
    const dir = join(workDir(id), 'exports')
    await fsp.mkdir(dir, { recursive: true })
    const score = await getScore(id)
    const part = score.parts.find((item) => item.id === partSelector || item.name === partSelector || item.role === partSelector)
    if (!part) throw new Error('找不到声部：' + partSelector)
    const safe = String(meta.title || 'score').replace(/[\\/:*?"<>|]/g, '_').slice(0, 50) +
      '_' + String(part.name).replace(/[\\/:*?"<>|]/g, '_') + (voice ? '_v' + voice : '') + '_AI跟唱'
    const out = join(dir, safe + '.mp3')
    const args = ['sing', '--score', join(workDir(id), 'score.json'), '--out', out,
      '--part', partSelector, '--profile', opts.profile || 'zh-c',
      '--tempo', String(opts.tempo || 1), '--count-in', String(opts.countIn == null ? 2 : opts.countIn),
      '--piano', String(opts.piano == null ? 0.08 : opts.piano),
      '--cache', join(workDir(id), 'sing-cache'), '--engine', opts.engineUrl || voiceEngineUrl,
      '--profiles-json', JSON.stringify(voiceProfiles)]
    if (voice) args.push('--voice', String(voice))
    if (ffmpegPath) args.push('--ffmpeg', ffmpegPath)
    const result = await runPython(args, { timeout: 30 * 60 * 1000 })
    return { ...result, name: basename(result.path), part: part.name, profile: opts.profile || 'zh-c' }
  }
  async function pageImage(id, page, dpi = 150) {
    const meta = await readMeta(id)
    const dir = join(workDir(id), 'pages')
    await fsp.mkdir(dir, { recursive: true })
    const out = join(dir, 'p' + page + '-' + dpi + '.png')
    if (fs.existsSync(out)) return out
    await runPython(['page', '--input', meta.source, '--page', String(page), '--out', out, '--dpi', String(dpi)])
    return out
  }

  async function removeWork(id) {
    const dir = workDir(id)
    await fsp.rm(dir, { recursive: true, force: true })
    return { removed: id }
  }

  const api = {
    dataDir,
    pythonPath,
    listWorks,
    importFile,
    recognize,
    getScore,
    patchWork,
    exportWork,
    singWork,
    pageImage,
    removeWork,
    async status() {
      return {
        ok: true,
        dataDir,
        pythonPath,
        engineDir: ENGINE_DIR,
        pythonExists: pythonPath === 'python' ? null : fs.existsSync(pythonPath),
        ffmpegPath,
        ffmpegExists: ffmpegPath === null ? false : (ffmpegPath === 'ffmpeg' ? null : fs.existsSync(ffmpegPath)),
        voiceEngineUrl,
        voiceProfiles: Object.keys(voiceProfiles),
        works: (await listWorks()).length,
      }
    },
  }

  /* ------------------------------------------------------------ HTTP layer */

  async function handleHttp(req, res) {
    try {
      const url = new URL(req.url || '/', 'http://localhost')
      const path = url.pathname.startsWith(ROUTE_PREFIX)
        ? url.pathname.slice(ROUTE_PREFIX.length) || '/'
        : url.pathname
      const method = (req.method || 'GET').toUpperCase()
      const query = url.searchParams

      if (method === 'GET' && path === '/status') {
        sendJson(res, 200, await api.status())
        return
      }
      if (method === 'GET' && path === '/works') {
        sendJson(res, 200, { works: await listWorks() })
        return
      }
      if (method === 'POST' && path === '/import') {
        const bytes = await readBody(req)
        const meta = await api.importFile({ bytes, filename: query.get('filename') || 'score.pdf' })
        sendJson(res, 200, { work: meta })
        return
      }
      const parts = path.split('/').filter(Boolean)
      if (parts[0] === 'works' && parts.length >= 2) {
        const id = decodeURIComponent(parts[1])
        if (parts.length === 2 && method === 'GET') {
          sendJson(res, 200, { work: await readMeta(id) })
          return
        }
        if (parts.length === 2 && method === 'DELETE') {
          sendJson(res, 200, await removeWork(id))
          return
        }
        if (parts[2] === 'score' && method === 'GET') {
          sendJson(res, 200, { score: await getScore(id) })
          return
        }
        if (parts[2] === 'recognize' && method === 'POST') {
          const body = await readBody(req, 1024 * 64)
          const parsed = body.length ? JSON.parse(body.toString('utf8')) : {}
          const meta = await api.recognize(id, parsed)
          sendJson(res, 200, { work: meta })
          return
        }
        if (parts[2] === 'patch' && method === 'POST') {
          const body = await readBody(req, 4 * 1024 * 1024)
          const parsed = body.length ? JSON.parse(body.toString('utf8')) : {}
          const score = await api.patchWork(id, parsed.ops || [])
          sendJson(res, 200, { score })
          return
        }
        if (parts[2] === 'export' && method === 'GET') {
          const format = query.get('format') || 'musicxml'
          const part = query.get('part') || undefined
          const voice = query.get('voice') ? Number(query.get('voice')) : undefined
          const result = await api.exportWork(id, format, part, voice, {
            timbre: query.get('timbre') || undefined,
            tempo: query.get('tempo') ? Number(query.get('tempo')) : undefined,
            countIn: query.get('countIn') ? Number(query.get('countIn')) : undefined,
            double: query.get('double') === '1',
            metronome: query.get('metronome') === '1',
          })
          sendJson(res, 200, { file: result, url: `${ROUTE_PREFIX}/works/${id}/download?format=${format}${part ? `&part=${encodeURIComponent(part)}` : ''}` })
          return
        }
        if (parts[2] === 'download' && method === 'GET') {
          const format = query.get('format') || 'musicxml'
          const part = query.get('part') || undefined
          const voice = query.get('voice') ? Number(query.get('voice')) : undefined
          const result = await api.exportWork(id, format, part, voice, {
            timbre: query.get('timbre') || undefined,
            tempo: query.get('tempo') ? Number(query.get('tempo')) : undefined,
            countIn: query.get('countIn') ? Number(query.get('countIn')) : undefined,
            double: query.get('double') === '1',
            metronome: query.get('metronome') === '1',
          })
          const bytes = await fsp.readFile(result.path)
          res.writeHead(200, {
            'content-type': mimeOf(result.name),
            'content-length': String(bytes.length),
            'content-disposition': `attachment; filename="${encodeURIComponent(result.name)}"`,
            'cache-control': 'no-store',
          })
          res.end(bytes)
          return
        }
        if (parts[2] === 'sing' && method === 'GET') {
          const score = await api.getScore(id)
          const partSelector = query.get('part') || score.parts[0].id
          const result = await api.singWork(id, partSelector, query.get('voice') ? Number(query.get('voice')) : undefined, {
            profile: query.get('profile') || 'zh-c',
            tempo: query.get('tempo') ? Number(query.get('tempo')) : 1,
            countIn: query.get('countIn') ? Number(query.get('countIn')) : 2,
          })
          if (query.get('download') === '1') {
            const bytes = await fsp.readFile(result.path)
            res.writeHead(200, {
              'content-type': 'audio/mpeg',
              'content-length': String(bytes.length),
              'content-disposition': `attachment; filename="${encodeURIComponent(result.name)}"`,
              'cache-control': 'no-store',
            })
            res.end(bytes)
          } else {
            sendJson(res, 200, { file: result })
          }
          return
        }
        if (parts[2] === 'page' && method === 'GET') {
          const page = Number(parts[3] || 1)
          const dpi = Number(query.get('dpi') || 150)
          const file = await api.pageImage(id, page, dpi)
          const bytes = await fsp.readFile(file)
          res.writeHead(200, {
            'content-type': 'image/png',
            'content-length': String(bytes.length),
            'cache-control': 'no-store',
          })
          res.end(bytes)
          return
        }
      }
      sendJson(res, 404, { error: `未知接口 ${method} ${path}` })
    } catch (error) {
      try {
        sendJson(res, 500, { error: errorMessage(error) })
      } catch {
        try { res.destroy() } catch { /* ignore */ }
      }
    }
  }

  return { api, handleHttp, dataDir }
}

/* ------------------------------------------------------------------ tools */

function statusTool(studio) {
  return {
    name: 'score_studio_status',
    description: '查看 Universal Score Studio 引擎状态：数据目录、Python 路径、已导入作品数量。用于排查识谱引擎是否可用。',
    parameters: { type: 'object', additionalProperties: false, properties: {} },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text(JSON.stringify(value, null, 1)),
    },
    async execute() {
      return await studio.api.status()
    },
  }
}

function importTool(studio) {
  return {
    name: 'score_studio_import',
    description: '把本地 PDF/PNG/JPG 乐谱导入 Universal Score Studio，返回作品编号。导入后可调用 score_studio_recognize 识谱，或在 Web 面板「通用乐谱工作室」里操作。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        path: { type: 'string', description: '乐谱文件路径（绝对路径或相对当前工作目录）' },
        title: { type: 'string', description: '可选标题；省略时读取 PDF 元数据/首页标题' },
      },
      required: ['path'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text('已导入作品 ' + value.id + '：' + value.title + '（' + value.pages + ' 页）'),
    },
    async execute(args) {
      const file = isAbsolute(args.path) ? args.path : join(process.cwd(), args.path)
      const bytes = await fsp.readFile(file)
      const meta = await studio.api.importFile({ bytes, filename: basename(file) })
      if (args.title) {
        meta.title = args.title
        await fsp.writeFile(join(studio.dataDir, 'works', meta.id, 'meta.json'), JSON.stringify(meta, null, 2), 'utf8')
      }
      return meta
    },
  }
}

function recognizeTool(studio) {
  return {
    name: 'score_studio_recognize',
    description: '识别已导入的乐谱（矢量五线谱引擎），生成统一的乐谱数据、MusicXML 与 MIDI。返回声部、小节、音符数量和识别告警。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: 'score_studio_import 返回的作品编号' },
        engine: { type: 'string', enum: ['vector'], description: '识别引擎；当前为矢量优先引擎' },
      },
      required: ['workId'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text([
        '识别完成：' + value.title + '（' + value.pages + ' 页，' + value.elapsedSeconds + ' 秒）',
        '声部：' + value.parts.map((part) => part.name).join(' / '),
        '小节 ' + value.measures + ' · 事件 ' + value.events + ' · 音符 ' + value.notes,
        '告警 ' + value.warnings + ' · 小节问题 ' + value.issues,
      ].join('\n')),
    },
    async execute(args) {
      const meta = await studio.api.recognize(args.workId, { engine: args.engine || 'vector' })
      const score = await studio.api.getScore(args.workId)
      return {
        id: meta.id,
        title: meta.title,
        engine: meta.engine,
        pages: meta.pages,
        elapsedSeconds: meta.elapsedSeconds,
        parts: score.parts.map((part) => ({ name: part.name, role: part.role, instrument: part.instrument })),
        measures: score.measures.length,
        events: score.events.length,
        notes: score.stats?.notes || 0,
        warnings: score.warnings?.length || 0,
        issues: score.issues?.length || 0,
      }
    },
  }
}

function tracksTool(studio) {
  return {
    name: 'score_studio_tracks',
    description: '列出某个乐谱作品的声部/轨道（名称、角色、乐器、音符数量）以及可播放的小节范围，用于选择练习声部或检查识谱结果。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: '作品编号' },
      },
      required: ['workId'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text(value.parts.map((part) => part.name + ' · ' + part.instrument + ' · ' + part.noteCount + ' 个音符').join('\n')),
    },
    async execute(args) {
      const score = await studio.api.getScore(args.workId)
      const counts = new Map()
      for (const event of score.events) {
        counts.set(event.partId, (counts.get(event.partId) || 0) + 1)
      }
      return {
        title: score.title,
        ensemble: score.ensemble,
        parts: score.parts.map((part) => ({
          id: part.id,
          name: part.name,
          role: part.role,
          instrument: part.instrument,
          program: part.program,
          events: counts.get(part.id) || 0,
          noteCount: (score.events || []).filter((e) => e.partId === part.id && e.kind === 'note').length,
        })),
        measures: score.measures.length,
        tempo: score.meta?.tempoBpm,
        timeSignature: score.meta?.timeSignature,
      }
    },
  }
}

function singVoiceTool(studio) {
  return {
    name: 'score_studio_sing_voice',
    description: '用本机克隆 TTS 音色把指定声部“强行唱”出来：逐字合成，再按每个音符的频率变调、按拍子拉伸，生成 AI 跟唱 MP3。需要本机 GPT-SoVITS 引擎在线（voice_engine start），并在 config.voiceProfiles 里配置音色档案（refAudio/promptText/language）；首次合成较慢。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: '作品编号' },
        part: { type: 'string', description: '声部：id/名称/角色，例如 Bass、p4' },
        voice: { type: 'integer', enum: [1, 2, 3], description: '第几层（B1/B2），省略则整个声部' },
        profile: { type: 'string', description: '本机音色档案，如 zh-c、zh-f、zh-b；默认 zh-c' },
        tempo: { type: 'number', description: '速度倍率，0.75 = 慢速，默认 1' },
        count_in: { type: 'integer', description: '预备拍数，默认 2' },
      },
      required: ['workId', 'part'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text('已生成 AI 跟唱：' + value.path + '（' + value.seconds + ' 秒）'),
    },
    async execute(args) {
      return await studio.api.singWork(args.workId, args.part, args.voice, {
        profile: args.profile, tempo: args.tempo, countIn: args.count_in,
      })
    },
  }
}
function exportVoiceTool(studio) {
  return {
    name: 'score_studio_export_voice',
    description: '把某个乐谱作品的指定声部/轨道单独导出为 MIDI、MP3 或 WAV（练习用伴奏/单声部示范）。part 可传声部 id、名称、角色或短名（如 Bass、S、p4）。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: '作品编号' },
        part: { type: 'string', description: '声部：id/名称/角色/短名，例如 Bass、Soprano、p4' },
        voice: { type: 'integer', enum: [1, 2, 3], description: '该声部内的第几层（B1/B2 这类分声部）；省略则整个声部' },
        timbre: { type: 'string', enum: ['piano', 'voice', 'auto'], description: '音色：人声（voice）/钢琴（piano）；跟唱建议 voice' },
        tempo: { type: 'number', description: '练习速度倍率，例如 0.75；默认 1' },
        count_in: { type: 'integer', description: '预备拍数（四分音符），默认 0；跟唱建议 2' },
        double: { type: 'boolean', description: '人声下叠一层轻钢琴，便于跟唱' },
        format: { type: 'string', enum: ['midi', 'mp3', 'wav'], description: '导出格式，默认 midi' },
      },
      required: ['workId', 'part'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text('已导出 ' + value.format + '：' + value.path + '（' + value.bytes + ' 字节）'),
    },
    async execute(args) {
      return await studio.api.exportWork(args.workId, args.format || 'midi', args.part, args.voice, {
        timbre: args.timbre, tempo: args.tempo, countIn: args.count_in, double: args.double,
      })
    },
  }
}
function exportTool(studio) {
  return {
    name: 'score_studio_export',
    description: '把识别结果导出为 MusicXML、MIDI 或 JSON，返回文件路径和大小。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: '作品编号' },
        format: { type: 'string', enum: ['musicxml', 'midi', 'json'], description: '导出格式' },
      },
      required: ['workId', 'format'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text('已导出 ' + value.format + '：' + value.path + '（' + value.bytes + ' 字节）'),
    },
    async execute(args) {
      const result = await studio.api.exportWork(args.workId, args.format)
      return result
    },
  }
}

/* ------------------------------------------------------------------- apply */

export function apply(ctx, config = {}) {
  const studio = createStudio(ctx, config)
  ctx.provide('scoreStudio', studio.api)

  for (const tool of [statusTool(studio), importTool(studio), recognizeTool(studio), tracksTool(studio), exportTool(studio), exportVoiceTool(studio), singVoiceTool(studio)]) {
    ctx.effect(() => ctx.tools.register(tool), `score-studio: tool ${tool.name}`)
  }

  let routeRegistered = false
  const claimRoute = (webServer) => {
    if (routeRegistered || !webServer) return
    routeRegistered = true
    const handler = (req, res) => {
      const rejection = trustRejection(ctx, req)
      if (rejection) {
        sendJson(res, rejection, { error: rejection === 401 ? 'unauthorized' : 'forbidden' })
        return
      }
      void studio.handleHttp(req, res)
    }
    ctx.effect(() => webServer.register({ kind: 'prefix', path: ROUTE_PREFIX, handler }), 'score-studio: http route')
  }
  claimRoute(ctx.get('webServer'))
  if (!routeRegistered) {
    ctx.on('internal/service', (serviceName, value) => {
      if (serviceName === 'webServer' && value) claimRoute(value)
    })
  }

  try {
    ctx.logger.info('score-studio ready: data at %s, python %s', studio.dataDir, studio.api.pythonPath)
  } catch {
    /* logger unavailable */
  }
}









