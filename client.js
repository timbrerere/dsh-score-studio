/**
 * Universal Score Studio — browser half.
 *
 * A full practice workbench: import, review, correct, play (multi-track),
 * loop, slow down, solo/mute voices, edit lyrics, export MusicXML/MIDI.
 * The omr engine lives in the host process (engine/cli.py) and is reached
 * through /score/api.
 */
window.__ModuleLoader__.load({
  id: 'dsh-score-studio',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useState, useEffect, useRef, useMemo, useCallback } = React

    const API = '/score/api'
    const FONT = 'inherit'

    const tone = {
      label: 'var(--dsw-alias-label-primary)',
      label2: 'var(--dsw-alias-label-secondary)',
      border: 'var(--dsw-alias-border-l1)',
      border2: 'var(--dsw-alias-border-l2)',
      bg1: 'var(--dsw-alias-bg-layer-1)',
      bg2: 'var(--dsw-alias-bg-layer-2)',
      brand: 'var(--dsw-alias-brand-primary)',
      error: 'var(--dsw-alias-state-error-primary)',
      success: 'var(--dsw-alias-state-success-primary)',
      warn: 'var(--dsw-alias-state-warn-primary)',
    }

    const css = `
      .uss-root, .uss-root * { box-sizing: border-box; }
      .uss-root { font-family: ${FONT}; color: ${tone.label}; font-size: 13px; line-height: 1.5; }
      .uss-cover { position: absolute; inset: 0; z-index: 40; background: var(--dsw-alias-bg-base); display: flex; flex-direction: column; }
      .uss-scroll::-webkit-scrollbar { width: 9px; height: 9px; }
      .uss-scroll::-webkit-scrollbar-thumb { background: var(--dsw-alias-border-l2); border-radius: 5px; }

      .uss-head { display: flex; align-items: center; gap: 14px; min-height: 58px; padding: 8px 18px;
                  border-bottom: 1px solid var(--dsw-alias-border-l3, rgba(0,0,0,.12));
                  flex: none; flex-wrap: wrap; }
      .uss-close { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 11px 0 9px;
                   border-radius: 8px; border: 1px solid var(--dsw-alias-border-l2); background: var(--dsw-alias-bg-layer-2);
                   color: var(--dsw-alias-label-primary); font: inherit; font-size: 12.5px; cursor: pointer; }
      .uss-close:hover { border-color: var(--dsw-alias-brand-primary); color: var(--dsw-alias-brand-primary); }
      .uss-head .divider { width: 1px; height: 22px; background: var(--dsw-alias-border-l1); }
      .uss-brand { display: flex; flex-direction: column; min-width: 0; max-width: 34vw; }
      .uss-brand b { font-size: 14px; font-weight: 650; letter-spacing: .2px;
                     overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .uss-brand span { font-size: 11.5px; color: var(--dsw-alias-label-secondary);
                        overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .uss-kbd { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-size: 10.5px;
                 border: 1px solid var(--dsw-alias-border-l2); border-bottom-width: 2px; border-radius: 4px;
                 padding: 0 4px; color: var(--dsw-alias-label-secondary); }

      .uss-btn { height: 30px; padding: 0 12px; border-radius: 8px; border: 1px solid var(--dsw-alias-border-l2);
                 background: var(--dsw-alias-bg-layer-2); color: var(--dsw-alias-label-primary); font-family: inherit;
                 font-size: 12.5px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
      .uss-btn:hover { border-color: var(--dsw-alias-brand-primary); color: var(--dsw-alias-brand-primary); }
      .uss-btn.primary { background: var(--dsw-alias-brand-primary); border-color: var(--dsw-alias-brand-primary);
                         color: var(--dsw-alias-label-primary-foreground, #fff); box-shadow: 0 1px 2px rgba(0,0,0,.16); }
      .uss-btn.primary:hover { color: var(--dsw-alias-label-primary-foreground, #fff); filter: brightness(1.06); }
      .uss-btn.small { height: 26px; padding: 0 9px; font-size: 11.5px; }
      .uss-btn.ghost { background: transparent; }
      .uss-btn:disabled { opacity: .45; cursor: default; }
      .uss-btn:disabled:hover { border-color: var(--dsw-alias-border-l2); color: var(--dsw-alias-label-primary); }
      .uss-input, .uss-select { height: 30px; padding: 0 9px; border-radius: 8px; border: 1px solid var(--dsw-alias-border-l2);
                                background: var(--dsw-alias-bg-layer-2); color: var(--dsw-alias-label-primary);
                                font-family: inherit; font-size: 12.5px; outline: none; min-width: 0; }
      .uss-input:focus, .uss-select:focus { border-color: var(--dsw-alias-brand-primary); }
      .uss-card { border: 1px solid var(--dsw-alias-border-l3, rgba(0,0,0,.12));
                  background: color-mix(in srgb, var(--dsw-alias-label-primary) 4%, var(--dsw-alias-bg-base));
                  border-radius: 12px; }
      .uss-chip { height: 26px; padding: 0 10px; border-radius: 13px; border: 1px solid var(--dsw-alias-border-l2);
                  background: transparent; color: var(--dsw-alias-label-secondary); font-size: 11.5px; cursor: pointer; }
      .uss-chip.on { border-color: var(--dsw-alias-brand-primary); color: var(--dsw-alias-brand-primary); background: color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, transparent); }
      .uss-seg { display: inline-flex; border: 1px solid var(--dsw-alias-border-l2); border-radius: 8px; overflow: hidden; height: 28px; background: var(--dsw-alias-bg-layer-2); }
      .uss-seg button { border: none; background: transparent; color: var(--dsw-alias-label-secondary); font: inherit; font-size: 12px; padding: 0 11px; cursor: pointer; }
      .uss-seg button.on { background: color-mix(in srgb, var(--dsw-alias-brand-primary) 14%, transparent); color: var(--dsw-alias-brand-primary); }
      .uss-seg button + button { border-left: 1px solid var(--dsw-alias-border-l2); }
      .uss-hero { border: 1px dashed var(--dsw-alias-border-l2); border-radius: 14px; padding: 30px 24px;
                  text-align: center;
                  background: color-mix(in srgb, var(--dsw-alias-label-primary) 3%, var(--dsw-alias-bg-base)); }
      .uss-hero.drag { border-color: var(--dsw-alias-brand-primary); background: color-mix(in srgb, var(--dsw-alias-brand-primary) 6%, transparent); }
      .uss-scroll { overflow: auto; }
      .uss-note-row:hover { background: var(--dsw-alias-bg-layer-2); }
      input[type=range].uss-range { accent-color: var(--dsw-alias-brand-primary); }
    `

    /* ------------------------------------------------------------- store */

    const studioStore = (typeof window !== 'undefined' && window.__ussStore) ? window.__ussStore : {
      open: false,
      listeners: new Set(),
      set(open) {
        studioStore.open = open
        for (const listener of studioStore.listeners) listener(open)
      },
      toggle() { studioStore.set(!studioStore.open) },
      subscribe(listener) {
        studioStore.listeners.add(listener)
        return () => studioStore.listeners.delete(listener)
      },
    }
    // a store left over from an older bundle may lack toggle()
    if (!studioStore.toggle) studioStore.toggle = () => studioStore.set(!studioStore.open)
    if (typeof window !== 'undefined') window.__ussStore = studioStore

    /* --------------------------------------------------------------- api */

    async function api(path, options) {
      const response = await fetch(API + path, options)
      const text = await response.text()
      let data = null
      try { data = text ? JSON.parse(text) : null } catch { /* not json */ }
      if (!response.ok) throw new Error((data && data.error) || text || ('HTTP ' + response.status))
      return data
    }

    /* ---------------------------------------------------------- playback */

    const INSTRUMENT_LABELS = {
      piano: '钢琴', 'electric-piano': '电钢琴', organ: '管风琴', harpsichord: '羽管键琴',
      guitar: '吉他', 'bass-guitar': '贝斯', violin: '小提琴', viola: '中提琴', cello: '大提琴',
      contrabass: '低音提琴', strings: '弦乐合奏', harp: '竖琴', flute: '长笛', oboe: '双簧管',
      clarinet: '单簧管', bassoon: '大管', saxophone: '萨克斯', trumpet: '小号', trombone: '长号',
      tuba: '大号', horn: '圆号', brass: '铜管合奏', timpani: '定音鼓', drums: '打击乐',
      'body-percussion': '身体打击乐', choir: '合唱“啊”', voice: '人声',
    }

    function familyOf(part) {
      const program = Number(part.program || 0)
      if (part.family === 'voice' || part.instrument === 'choir') return 'choir'
      if (part.family === 'piano' || (program >= 0 && program <= 7)) return 'piano'
      if (program >= 24 && program <= 31) return 'guitar'
      if (program >= 32 && program <= 39) return 'bass'
      if (program >= 40 && program <= 47) return 'strings'
      if (program >= 56 && program <= 63) return 'brass'
      if (program >= 64 && program <= 71) return 'reed'
      if (program >= 72 && program <= 79) return 'flute'
      if (program >= 16 && program <= 23) return 'organ'
      return 'piano'
    }

    function synthNote(ctx, out, midi, duration, timbre, when, velocity) {
      const freq = 440 * Math.pow(2, (midi - 69) / 12)
      const gain = ctx.createGain()
      gain.connect(out)
      const peak = Math.max(0.02, Math.min(0.55, (velocity || 0.6) * 0.32))
      const nodes = []
      const add = (node) => { nodes.push(node) }

      if (timbre === 'piano') {
        const filter = ctx.createBiquadFilter()
        filter.type = 'lowpass'
        filter.frequency.setValueAtTime(Math.min(12000, freq * 9), when)
        filter.Q.value = 0.6
        filter.connect(gain)
        for (const [ratio, level] of [[1, 1], [2.002, 0.32], [3.005, 0.12]]) {
          const osc = ctx.createOscillator()
          osc.type = 'sine'
          osc.frequency.value = freq * ratio
          const g = ctx.createGain()
          g.gain.value = level
          osc.connect(g).connect(filter)
          osc.start(when); osc.stop(when + duration + 0.4)
          add(osc)
        }
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.exponentialRampToValueAtTime(peak * 1.5, when + 0.01)
        gain.gain.exponentialRampToValueAtTime(Math.max(0.0005, peak * 0.25), when + Math.min(duration, 1.2))
        gain.gain.exponentialRampToValueAtTime(0.0001, when + duration + 0.25)
      } else if (timbre === 'guitar') {
        const osc = ctx.createOscillator()
        osc.type = 'triangle'
        osc.frequency.value = freq
        const filter = ctx.createBiquadFilter()
        filter.type = 'lowpass'
        filter.frequency.setValueAtTime(Math.min(9000, freq * 7), when)
        filter.frequency.exponentialRampToValueAtTime(Math.max(300, freq), when + duration)
        osc.connect(filter).connect(gain)
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.exponentialRampToValueAtTime(peak, when + 0.006)
        gain.gain.exponentialRampToValueAtTime(0.0001, when + Math.max(0.25, duration * 0.9))
        osc.start(when); osc.stop(when + duration + 0.1)
        add(osc)
      } else if (timbre === 'strings' || timbre === 'choir') {
        const filter = ctx.createBiquadFilter()
        if (timbre === 'choir') {
          filter.type = 'bandpass'
          filter.frequency.value = 780
          filter.Q.value = 1.1
        } else {
          filter.type = 'lowpass'
          filter.frequency.value = Math.min(5200, freq * 6)
          filter.Q.value = 0.4
        }
        filter.connect(gain)
        const vibrato = ctx.createOscillator()
        vibrato.type = 'sine'
        vibrato.frequency.value = timbre === 'choir' ? 5.1 : 5.8
        const vibratoGain = ctx.createGain()
        vibratoGain.gain.value = freq * (timbre === 'choir' ? 0.008 : 0.005)
        vibrato.connect(vibratoGain)
        for (const detune of [-7, 0, 7]) {
          const osc = ctx.createOscillator()
          osc.type = timbre === 'choir' ? 'sawtooth' : 'sawtooth'
          osc.frequency.value = freq
          osc.detune.value = detune
          vibratoGain.connect(osc.frequency)
          const g = ctx.createGain()
          g.gain.value = 0.5
          osc.connect(g).connect(filter)
          osc.start(when); osc.stop(when + duration + 0.3)
          add(osc)
        }
        vibrato.start(when); vibrato.stop(when + duration + 0.3)
        add(vibrato)
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.linearRampToValueAtTime(peak * 0.9, when + Math.min(0.12, duration / 3))
        gain.gain.setValueAtTime(peak * 0.9, when + duration * 0.8)
        gain.gain.exponentialRampToValueAtTime(0.0001, when + duration + 0.2)
      } else if (timbre === 'bass') {
        const osc = ctx.createOscillator()
        osc.type = 'sine'
        osc.frequency.value = freq
        const osc2 = ctx.createOscillator()
        osc2.type = 'triangle'
        osc2.frequency.value = freq
        const g2 = ctx.createGain(); g2.gain.value = 0.35
        osc.connect(gain); osc2.connect(g2).connect(gain)
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.exponentialRampToValueAtTime(peak * 1.1, when + 0.02)
        gain.gain.exponentialRampToValueAtTime(0.0001, when + Math.max(0.2, duration))
        osc.start(when); osc.stop(when + duration + 0.1)
        osc2.start(when); osc2.stop(when + duration + 0.1)
        add(osc); add(osc2)
      } else if (timbre === 'flute') {
        const osc = ctx.createOscillator()
        osc.type = 'sine'
        osc.frequency.value = freq
        const noise = ctx.createBufferSource()
        const buffer = ctx.createBuffer(1, 2048, ctx.sampleRate)
        const data = buffer.getChannelData(0)
        for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * 0.25
        noise.buffer = buffer
        const nf = ctx.createBiquadFilter()
        nf.type = 'bandpass'; nf.frequency.value = freq * 2; nf.Q.value = 1.2
        const ng = ctx.createGain(); ng.gain.value = 0.12
        noise.connect(nf).connect(ng).connect(gain)
        osc.connect(gain)
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.linearRampToValueAtTime(peak * 0.8, when + 0.06)
        gain.gain.exponentialRampToValueAtTime(0.0001, when + duration + 0.1)
        osc.start(when); osc.stop(when + duration + 0.1)
        noise.start(when); noise.stop(when + duration + 0.1)
        add(osc); add(noise)
      } else if (timbre === 'brass') {
        const osc = ctx.createOscillator()
        osc.type = 'sawtooth'
        osc.frequency.value = freq
        const filter = ctx.createBiquadFilter()
        filter.type = 'lowpass'
        filter.frequency.setValueAtTime(Math.min(7000, freq * 4), when)
        filter.frequency.linearRampToValueAtTime(Math.min(9000, freq * 7), when + 0.12)
        filter.Q.value = 1.2
        osc.connect(filter).connect(gain)
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.linearRampToValueAtTime(peak, when + 0.05)
        gain.gain.setValueAtTime(peak, when + duration * 0.75)
        gain.gain.exponentialRampToValueAtTime(0.0001, when + duration + 0.12)
        osc.start(when); osc.stop(when + duration + 0.15)
        add(osc)
      } else {
        // reed (clarinet / sax) and generic
        const osc = ctx.createOscillator()
        osc.type = timbre === 'reed' ? 'square' : 'triangle'
        osc.frequency.value = freq
        const filter = ctx.createBiquadFilter()
        filter.type = 'lowpass'
        filter.frequency.value = Math.min(6000, freq * 5)
        filter.Q.value = 1.4
        osc.connect(filter).connect(gain)
        gain.gain.setValueAtTime(0.0001, when)
        gain.gain.linearRampToValueAtTime(peak, when + 0.04)
        gain.gain.setValueAtTime(peak, when + duration * 0.8)
        gain.gain.exponentialRampToValueAtTime(0.0001, when + duration + 0.15)
        osc.start(when); osc.stop(when + duration + 0.2)
        add(osc)
      }
    }

    class ScorePlayer {
      constructor() {
        this.ctx = null
        this.master = null
        this.partGains = new Map()
        this.sources = []
        this.timer = null
        this.posQ = 0
        this.lastCtx = 0
        this.playing = false
        this.tempo = 1
        this.loop = null
        this.onTick = null
        this.score = null
        this.mixer = {}
        this.scheduledUntil = 0
        this.partTimbre = new Map()
      }

      ensure() {
        if (!this.ctx) {
          const Ctx = window.AudioContext || window.webkitAudioContext
          this.ctx = new Ctx()
          this.master = this.ctx.createGain()
          this.master.gain.value = 0.8
          this.master.connect(this.ctx.destination)
        }
        return this.ctx
      }

      secPerQuarter() {
        const bpm = Number(this.score?.meta?.tempoBpm || 96)
        return 60 / Math.max(20, bpm * this.tempo)
      }

      load(score) {
        this.stop()
        this.score = score
        this.posQ = 0
      }

      buildChannels() {
        const ctx = this.ensure()
        for (const [id, node] of this.partGains) node.disconnect()
        this.partGains.clear()
        for (const part of this.score?.parts || []) {
          const gain = ctx.createGain()
          gain.connect(this.master)
          this.partGains.set(part.id, gain)
          this.partTimbre.set(part.id, familyOf(part))
        }
        this.applyMixer()
      }

      applyMixer() {
        const anySolo = Object.values(this.mixer).some((m) => m && m.solo)
        for (const part of this.score?.parts || []) {
          const gain = this.partGains.get(part.id)
          if (!gain) continue
          const mix = this.mixer[part.id] || { mute: false, solo: false, volume: 1 }
          let value = Number(mix.volume == null ? 1 : mix.volume)
          if (mix.mute) value = 0
          else if (anySolo && !mix.solo) value *= 0.12
          gain.gain.value = Math.max(0, Math.min(1.6, value))
        }
      }

      setMixer(mixer) {
        this.mixer = mixer || {}
        this.applyMixer()
      }

      setTempo(percent) {
        const wasPlaying = this.playing
        const position = this.posQ
        if (wasPlaying) this.pause()
        this.tempo = Math.max(0.2, Math.min(2, percent / 100))
        this.posQ = position
        if (wasPlaying) this.play()
      }

      setLoop(loop) {
        this.loop = loop && loop.enabled && loop.end > loop.start ? loop : null
      }

      currentQuarter() {
        if (!this.playing || !this.ctx) return this.posQ
        const secPerQuarter = this.secPerQuarter()
        let value = this.lastPosQ + (this.ctx.currentTime - this.lastCtx) / secPerQuarter
        if (this.loop && value >= this.loop.end) {
          const span = this.loop.end - this.loop.start
          value = this.loop.start + ((value - this.loop.start) % Math.max(0.001, span))
        }
        return value
      }

      play() {
        if (!this.score || !this.score.events?.length) return
        const ctx = this.ensure()
        if (ctx.state === 'suspended') ctx.resume()
        if (!this.partGains.size) this.buildChannels()
        this.playing = true
        this.lastCtx = ctx.currentTime
        this.lastPosQ = this.posQ
        this.scheduledUntil = this.posQ
        this.tick()
        this.timer = setInterval(() => this.tick(), 60)
      }

      pause() {
        if (!this.playing) return
        this.posQ = this.currentQuarter()
        this.playing = false
        clearInterval(this.timer)
        this.timer = null
        this.stopSources()
      }

      stop() {
        this.pause()
        this.posQ = 0
      }

      seek(quarter) {
        const wasPlaying = this.playing
        if (wasPlaying) this.pause()
        this.posQ = Math.max(0, quarter)
        if (wasPlaying) this.play()
      }

      stopSources() {
        for (const source of this.sources) {
          try { source.stop() } catch { /* already stopped */ }
        }
        this.sources = []
      }

      tick() {
        if (!this.playing || !this.score) return
        const ctx = this.ctx
        const secPerQuarter = this.secPerQuarter()
        const pos = this.currentQuarter()
        // loop jump: stop scheduled note tails and continue from loop start
        if (this.loop && this.posQ >= this.loop.end - 0.001) {
          this.posQ = this.loop.start
          this.lastCtx = ctx.currentTime
          this.lastPosQ = this.loop.start
          this.scheduledUntil = this.loop.start
          this.stopSources()
          return
        }
        if (this.loop && pos >= this.loop.end) {
          this.posQ = this.loop.start
          this.lastCtx = ctx.currentTime
          this.lastPosQ = this.loop.start
          this.scheduledUntil = this.loop.start
          this.stopSources()
          return
        }
        const horizon = pos + Math.min(1.2, 0.25 / Math.max(0.25, this.tempo * 0.8))
        const notes = this.score.events
        for (const event of notes) {
          if (event.kind !== 'note' || !event.pitches) continue
          const start = event.start
          if (start < this.scheduledUntil - 0.0001 || start >= horizon) continue
          if (start < pos - 0.02) continue
          const gain = this.partGains.get(event.partId)
          if (!gain) continue
          const when = ctx.currentTime + Math.max(0, (start - pos) * secPerQuarter)
          const duration = Math.max(0.05, event.duration * secPerQuarter)
          const timbre = this.partTimbre.get(event.partId) || 'piano'
          for (const pitch of event.pitches) {
            try {
              synthNote(ctx, gain, pitch.midi, duration, timbre, when, event.kind === 'note' ? 0.62 : 0.5)
            } catch { /* synthesis failure should not stop playback */ }
          }
        }
        this.scheduledUntil = Math.max(this.scheduledUntil, horizon)
        this.posQ = pos
        if (this.onTick) this.onTick(pos)
      }
    }

    /* ------------------------------------------------------------ helpers */

    function formatTime(seconds) {
      if (!isFinite(seconds) || seconds < 0) seconds = 0
      const m = Math.floor(seconds / 60)
      const s = Math.floor(seconds % 60)
      return m + ':' + String(s).padStart(2, '0')
    }

    function measureAt(score, quarter) {
      if (!score) return null
      let best = score.measures[0]
      for (const measure of score.measures) {
        if (measure.start <= quarter + 0.0001) best = measure
        else break
      }
      return best || null
    }

    function measureQuarter(score, index) {
      const measure = score?.measures?.[index]
      return measure ? measure.start : 0
    }

    const PITCH_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    function pitchName(pitch) {
      if (typeof pitch.midi === 'number') {
        return PITCH_NAMES[((pitch.midi % 12) + 12) % 12] + (Math.floor(pitch.midi / 12) - 1)
      }
      const name = (pitch.step || 'C') + (pitch.alter === 1 ? '#' : pitch.alter === -1 ? 'b' : '')
      return name + pitch.octave
    }

    const STYLE = {
      row: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
      col: { display: 'flex', flexDirection: 'column', gap: 8 },
      subtle: { color: tone.label2, fontSize: 12, lineHeight: 1.55 },
      title: { fontSize: 15, fontWeight: 600, margin: 0 },
      h2: { fontSize: 13, fontWeight: 600, margin: '0 0 8px' },
      badge: { fontSize: 11, padding: '1px 7px', borderRadius: 8, border: `1px solid ${tone.border}`, color: tone.label2 },
    }

    function Icon({ name, size = 14 }) {
      const paths = {
        play: 'M4 3l9 5-9 5z',
        pause: 'M4 3h3v10H4zM9 3h3v10H9z',
        stop: 'M3 3h10v10H3z',
        reset: 'M8 3a5 5 0 1 1-4.5 2.8M3 3v3h3',
        note: 'M6 3v8.5a2 2 0 1 0 1 1.7V6l5-1.2v5.7a2 2 0 1 0 1 1.7V3l-7 1.6z',
        close: 'M3 3l10 10M13 3L3 13',
        folder: 'M2 4h4l1.5 2H14v7H2z',
        export: 'M8 2v8M5 7l3 3 3-3M3 13h10',
        plus: 'M8 3v10M3 8h10',
        meter: 'M3 12V6M6 12V3M9 12V7M12 12V4',
      }
      return h('svg', { width: size, height: size, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
        h('path', { d: paths[name] || paths.note }))
    }

    /* ------------------------------------------------------------- views */

    function Home({ onOpen, onUpload, works, busy, loading, refresh }) {
      const fileRef = useRef(null)
      const [drag, setDrag] = useState(false)

      const statusOf = (work) => {
        if (work.status === 'ready') return { text: '已识别', color: tone.success }
        if (work.status === 'failed') return { text: '识别失败', color: tone.error }
        if (work.status === 'recognizing') return { text: '识别中', color: tone.warn }
        return { text: '待识别', color: tone.label2 }
      }

      const cards = works.map((work) => {
        const status = statusOf(work)
        return h('button', {
          key: work.id,
          disabled: busy,
          onClick: () => { if (!busy) onOpen(work.id) },
          className: 'uss-card',
          style: {
            textAlign: 'left', padding: '14px 16px', cursor: 'pointer', width: '100%',
            color: tone.label, background: tone.bg1, font: 'inherit', display: 'block',
          },
        },
          h('div', { style: { display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 } },
            h('span', { style: { flex: 1, minWidth: 0, fontWeight: 600, fontSize: 14, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } },
              work.title || work.filename),
            h('span', {
              style: {
                flex: '0 0 auto', fontSize: 10.5, lineHeight: 1, padding: '3px 7px', borderRadius: 9,
                color: status.color, background: 'color-mix(in srgb, ' + status.color + ' 14%, transparent)',
                border: '1px solid color-mix(in srgb, ' + status.color + ' 32%, transparent)',
              },
            }, status.text)),
          h('div', { style: { ...STYLE.subtle, fontSize: 11.5 } },
            [
              work.ensemble && work.ensemble.label,
              (work.pages || '?') + ' 页',
              (work.stats?.measures || 0) + ' 小节',
              (work.stats?.notes || 0) + ' 音符',
            ].filter(Boolean).join('  ·  ')),
          h('div', { style: { ...STYLE.subtle, fontSize: 11, marginTop: 4, opacity: .75 } },
            work.createdAt ? new Date(work.createdAt).toLocaleString() : ''))
      })

      const dropzone = h('div', {
        className: 'uss-hero' + (drag ? ' drag' : ''),
        onDragOver: (event) => { event.preventDefault(); setDrag(true) },
        onDragLeave: () => setDrag(false),
        onDrop: (event) => {
          event.preventDefault()
          setDrag(false)
          const file = event.dataTransfer.files && event.dataTransfer.files[0]
          if (file) onUpload(file)
        },
      },
        h('div', { style: { fontSize: 15, fontWeight: 600, marginBottom: 4 } },
          busy ? '正在导入并识别…' : '把 PDF / 图片乐谱拖到这里'),
        h('div', { style: STYLE.subtle }, '支持 PDF、PNG、JPG；多页乐谱会逐页识别。识别后可校对、分声部播放、导出 MusicXML 与 MIDI。'),
        h('div', { style: { ...STYLE.row, justifyContent: 'center', marginTop: 12 } },
          h('button', { className: 'uss-btn primary', onClick: (event) => { event.stopPropagation(); fileRef.current && fileRef.current.click() } },
            h(Icon, { name: 'plus' }), '选择文件')),
        h('input', {
          ref: fileRef, type: 'file', accept: '.pdf,.png,.jpg,.jpeg,.webp', style: { display: 'none' },
          onChange: (event) => {
            const file = event.target.files && event.target.files[0]
            if (file) onUpload(file)
            event.target.value = ''
          },
        }))

      const header = h('div', { style: { marginBottom: 20 } },
        h('h1', { style: { margin: 0, fontSize: 20, fontWeight: 650, letterSpacing: '.2px' } }, '乐谱工作室'),
        h('div', { style: { ...STYLE.subtle, marginTop: 4 } },
          'Universal Score Studio · 五线谱识别、校对、分声部播放，可导出 MusicXML 与 MIDI'))

      const listHeader = h('div', { style: { ...STYLE.row, justifyContent: 'space-between', margin: '0 0 10px' } },
        h('h2', { style: { margin: 0, fontSize: 13, fontWeight: 600 } }, '最近的作品'),
        h('button', { className: 'uss-btn small ghost', onClick: refresh }, '刷新列表'))

      const list = works.length === 0
        ? h('div', { className: 'uss-card', style: { padding: '22px 20px', textAlign: 'center', color: tone.label2, fontSize: 12 } },
          loading ? '正在读取作品…' : '还没有作品。上传一张乐谱，识别完成后就能在这里打开。')
        : h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 10 } }, cards)

      return h('div', { className: 'uss-scroll', style: { flex: 1, padding: '26px 30px 40px', overflow: 'auto' } },
        h('div', { style: { maxWidth: 1060, margin: '0 auto' } }, header, dropzone,
          busy && h('div', { style: { marginTop: 10, fontSize: 11.5, color: tone.brand } }, '正在处理，请稍候…'),
          h('div', { style: { height: 22 } }), listHeader, list))
    }

    function Transport({ score, player, position, playing, tempo, setTempo, loop, setLoop, onSeek, onPlayPause, onStop }) {
      const total = score?.stats?.durationQuarters || 0
      const currentMeasure = measureAt(score, position)
      const secPerQuarter = 60 / (Number(score?.meta?.tempoBpm || 96) * (tempo || 1))
      const seconds = position * secPerQuarter
      const totalSeconds = total * secPerQuarter
      const [loopA, setLoopA] = useState(1)
      const [loopB, setLoopB] = useState(Math.min(4, score?.measures.length || 4))
      useEffect(() => {
        setLoopB(Math.min(4, score?.measures.length || 4))
        setLoopA(1)
      }, [score?.id])
      const applyLoop = (enabled, a, b) => {
        const start = measureQuarter(score, Math.max(0, a - 1))
        const endMeasure = score?.measures?.[Math.min(score.measures.length - 1, b - 1)]
        const end = endMeasure ? endMeasure.start + endMeasure.duration : total
        setLoop({ enabled, start, end, a, b })
      }
      return h('div', { style: { borderTop: `1px solid ${tone.border}`, background: tone.bg1, padding: '10px 16px' } },
        h('div', { style: { ...STYLE.row, justifyContent: 'space-between' } },
          h('div', { style: STYLE.row },
            h('button', { className: 'uss-btn primary', onClick: onPlayPause, style: { width: 40, justifyContent: 'center' }, title: playing ? '暂停' : '播放' }, h(Icon, { name: playing ? 'pause' : 'play' })),
            h('button', { className: 'uss-btn ghost', onClick: onStop, title: '停止' }, h(Icon, { name: 'stop' })),
            h('div', { style: { ...STYLE.subtle, minWidth: 128, fontVariantNumeric: 'tabular-nums' } },
              formatTime(seconds) + ' / ' + formatTime(totalSeconds) + (currentMeasure ? ' · 第 ' + currentMeasure.number + ' 小节' : '')),
          ),
          h('div', { style: { ...STYLE.row, flex: 1, maxWidth: 520 } },
            h('div', { style: { ...STYLE.subtle, whiteSpace: 'nowrap' } }, '速度'),
            h('input', {
              type: 'range', className: 'uss-range', min: 30, max: 150, step: 5, value: Math.round(tempo * 100),
              onChange: (event) => setTempo(Number(event.target.value) / 100), style: { flex: 1, minWidth: 120 },
            }),
            h('div', { style: { ...STYLE.subtle, minWidth: 42, textAlign: 'right' } }, Math.round(tempo * 100) + '%'),
          ),
          h('div', { style: STYLE.row },
            h('span', { style: STYLE.subtle }, '循环'),
            h('input', { className: 'uss-input', style: { width: 54 }, type: 'number', min: 1, max: score?.measures.length || 1, value: loopA, onChange: (event) => { const value = Number(event.target.value) || 1; setLoopA(value); applyLoop(loop.enabled, value, loopB) } }),
            h('span', { style: STYLE.subtle }, '—'),
            h('input', { className: 'uss-input', style: { width: 54 }, type: 'number', min: 1, max: score?.measures.length || 1, value: loopB, onChange: (event) => { const value = Number(event.target.value) || 1; setLoopB(value); applyLoop(loop.enabled, loopA, value) } }),
            h('button', { className: 'uss-chip' + (loop.enabled ? ' on' : ''), onClick: () => applyLoop(!loop.enabled, loopA, loopB) }, loop.enabled ? '循环中' : '开启'),
            h('button', { className: 'uss-btn small ghost', onClick: () => { const start = measureQuarter(score, Math.max(0, (currentMeasure?.index || 0))); onSeek(start) } }, '从本节播放'),
          )))
    }

    function PartsPanel({ score, workId, mixer, setMixer, selectedPart, setSelectedPart, onRename, onInstrument, practicePreset, ensemble }) {
      const anySolo = Object.values(mixer).some((m) => m && m.solo)
      const [exportVoice, setExportVoice] = useState(null)
      const [exportTimbre, setExportTimbre] = useState('voice')
      const [exportTempo, setExportTempo] = useState(1)
      const [exportCountIn, setExportCountIn] = useState(2)
      const [exportDouble, setExportDouble] = useState(true)
      useEffect(() => { setExportVoice(null) }, [selectedPart])
      const voices = useMemo(() => {
        if (!selectedPart) return []
        const values = new Set()
        for (const event of score?.events || []) {
          if (event.partId === selectedPart && event.kind === 'note') values.add(Number(event.voice || 1))
        }
        return Array.from(values).sort((a, b) => a - b)
      }, [score, selectedPart])
      const update = (id, patch) => {
        const next = { ...mixer, [id]: { ...(mixer[id] || { mute: false, solo: false, volume: 1 }), ...patch } }
        setMixer(next)
      }
      return h('div', { style: { width: 290, minWidth: 260, borderRight: `1px solid ${tone.border}`, display: 'flex', flexDirection: 'column' } },
        h('div', { style: { padding: '12px 12px 6px' } },
          h('div', { style: { ...STYLE.row, justifyContent: 'space-between', marginBottom: 8 } },
            h('div', { style: STYLE.h2 }, '声部 / 轨道'),
            h('span', { style: STYLE.badge }, (ensemble?.label || '') )),
          h('div', { style: { ...STYLE.row, gap: 6 } },
            practicePreset && h('button', { className: 'uss-chip', onClick: () => practicePreset('solo-selected'), title: '只播放当前声部' }, '只听所选'),
            practicePreset && h('button', { className: 'uss-chip', onClick: () => practicePreset('all'), title: '全部声部' }, '全体'),
            practicePreset && h('button', { className: 'uss-chip', onClick: () => practicePreset('accent'), title: '当前声部突出' }, '突出'),
            practicePreset && h('button', { className: 'uss-chip', onClick: () => practicePreset('mute'), title: '静音当前声部，自己唱/奏' }, '静音跟唱')),
        ),
        h('div', { className: 'uss-scroll', style: { flex: 1, padding: '4px 10px 12px', overflow: 'auto' } },
          score?.parts.map((part) => {
            const mix = mixer[part.id] || { mute: false, solo: false, volume: 1 }
            return h('div', {
              key: part.id,
              onClick: () => setSelectedPart(part.id),
              style: {
                padding: '8px 8px', borderRadius: 8, marginBottom: 5, cursor: 'pointer',
                border: `1px solid ${selectedPart === part.id ? tone.brand : 'transparent'}`,
                background: selectedPart === part.id ? 'color-mix(in srgb, var(--dsw-alias-brand-primary) 8%, transparent)' : 'transparent',
              },
            },
              h('div', { style: { ...STYLE.row, gap: 6 } },
                h('span', { style: { width: 9, height: 9, borderRadius: 5, background: part.color || '#888', flex: '0 0 auto' } }),
                h('input', {
                  className: 'uss-input', value: part.name, onClick: (event) => event.stopPropagation(),
                  onChange: (event) => onRename(part.id, event.target.value),
                  style: { height: 24, flex: 1, minWidth: 40, fontSize: 12, padding: '0 6px', background: 'transparent', border: '1px solid transparent' },
                }),
                h('button', {
                  className: 'uss-btn small ghost', title: '静音', onClick: (event) => { event.stopPropagation(); update(part.id, { mute: !mix.mute }) },
                  style: { color: mix.mute ? tone.error : tone.label2, padding: '0 5px' },
                }, 'M'),
                h('button', {
                  className: 'uss-btn small ghost', title: '独奏', onClick: (event) => { event.stopPropagation(); update(part.id, { solo: !mix.solo }) },
                  style: { color: mix.solo ? tone.success : tone.label2, padding: '0 5px' },
                }, 'S')),
              h('div', { style: { ...STYLE.row, marginTop: 5, gap: 6 } },
                h('select', {
                  className: 'uss-select', value: part.instrument, onClick: (event) => event.stopPropagation(),
                  onChange: (event) => onInstrument(part.id, event.target.value),
                  style: { height: 24, fontSize: 11, flex: 1, padding: '0 4px' },
                }, Object.entries(INSTRUMENT_LABELS).map(([value, label]) => h('option', { key: value, value }, label))),
                h('input', {
                  type: 'range', className: 'uss-range', min: 0, max: 130, value: Math.round((mix.volume == null ? 1 : mix.volume) * 100),
                  onClick: (event) => event.stopPropagation(),
                  onChange: (event) => update(part.id, { volume: Number(event.target.value) / 100 }),
                  style: { width: 66 },
                })),
            )
          })),
        h('div', { style: { padding: '8px 12px', borderTop: `1px solid ${tone.border}`, ...STYLE.subtle } },
          h('div', { style: { marginBottom: 6 } }, 'M 静音 · S 独奏 · 点击声部后可用「只听所选 / 突出 / 静音跟唱」'),
          selectedPart && h('div', null,
            h('div', { style: { color: tone.label, marginBottom: 5 } }, '导出所选声部：' + (score.parts.find((part) => part.id === selectedPart)?.name || '')),
            voices.length > 1 && h('div', { style: { ...STYLE.row, gap: 5, marginBottom: 5 } },
              h('button', { className: 'uss-chip' + (exportVoice === null ? ' on' : ''), onClick: () => setExportVoice(null) }, '整个声部'),
              voices.map((voice) => h('button', {
                key: voice,
                className: 'uss-chip' + (exportVoice === voice ? ' on' : ''),
                onClick: () => setExportVoice(voice),
              }, '第' + voice + '层' + (voice === 1 ? '（B1）' : '')))),
            h('div', { style: { ...STYLE.row, gap: 5, marginBottom: 5 } },
              h('select', {
                className: 'uss-select', style: { height: 24, fontSize: 11, flex: 1 },
                value: exportTimbre, onChange: (event) => setExportTimbre(event.target.value),
              },
                h('option', { value: 'voice' }, '人声音色'),
                h('option', { value: 'piano' }, '钢琴音色')),
              h('select', {
                className: 'uss-select', style: { height: 24, fontSize: 11, width: 68 },
                value: String(exportTempo), onChange: (event) => setExportTempo(Number(event.target.value)),
              },
                h('option', { value: '1' }, '100%'),
                h('option', { value: '0.75' }, '75%'),
                h('option', { value: '0.6' }, '60%')),
              h('label', { style: { ...STYLE.subtle, display: 'flex', alignItems: 'center', gap: 4 } },
                h('input', { type: 'checkbox', checked: exportDouble, onChange: (event) => setExportDouble(event.target.checked) }),
                '跟唱叠钢琴')),
            h('div', { style: { ...STYLE.subtle, marginBottom: 5 } }, '预备拍 ' + exportCountIn + ' 拍',
              h('button', { className: 'uss-btn small ghost', style: { marginLeft: 6 }, onClick: () => setExportCountIn(exportCountIn === 2 ? 0 : 2) }, exportCountIn ? '取消' : '加 2 拍')),
            h('div', { style: { ...STYLE.row, gap: 6 } },
              ['midi', 'mp3', 'wav'].map((format) => {
                const audioQuery = format === 'midi' ? '' : `&timbre=${exportTimbre}&tempo=${exportTempo}&countIn=${exportCountIn}${exportDouble ? '&double=1' : ''}`
                return h('a', {
                  key: format,
                  className: 'uss-btn small' + (format === 'wav' ? ' ghost' : ''),
                  href: `${API}/works/${workId}/download?format=${format}&part=${encodeURIComponent(selectedPart)}${exportVoice ? `&voice=${exportVoice}` : ''}${audioQuery}`,
                  download: true, style: { textDecoration: 'none' },
                }, format.toUpperCase())
              }),
              h('a', {
                className: 'uss-btn small',
                href: `${API}/works/${workId}/sing?download=1&part=${encodeURIComponent(selectedPart)}${exportVoice ? `&voice=${exportVoice}` : ''}&profile=zh-c&tempo=${exportTempo}&countIn=${exportCountIn}`,
                download: true, style: { textDecoration: 'none' },
                title: '用本机克隆音色逐字合成并变调；首次很慢，缓存后很快',
              }, 'AI 跟唱')))))
    }

    function PianoRoll({ score, selectedPart, onSelectEvent, selectedEvent, position, onSeek }) {
      const ref = useRef(null)
      const [width, setWidth] = useState(900)
      useEffect(() => {
        const el = ref.current
        if (!el) return
        const observer = new ResizeObserver(() => setWidth(Math.max(320, el.clientWidth - 8)))
        observer.observe(el)
        return () => observer.disconnect()
      }, [])
      const total = Math.max(1, score?.stats?.durationQuarters || 1)
      const pitches = score?.events.flatMap((event) => (event.pitches || []).map((p) => p.midi)) || [60]
      const minPitch = Math.max(12, Math.min(...pitches) - 2)
      const maxPitch = Math.min(110, Math.max(...pitches) + 2)
      const span = Math.max(12, maxPitch - minPitch)
      const height = 430
      const left = 34
      const plotWidth = Math.max(40, width - left)
      const x = (quarter) => left + (quarter / total) * plotWidth
      const y = (midi) => 16 + ((maxPitch - midi) / span) * (height - 40)
      const noteHeight = Math.max(2, Math.min(8, (height - 40) / span - 0.6))
      const measures = score?.measures || []
      const notes = (score?.events || []).filter((event) => event.kind === 'note' && event.pitches)
      const colorOf = (partId) => score.parts.find((part) => part.id === partId)?.color || '#6b7dff'
      return h('div', { ref, style: { flex: 1, overflow: 'hidden', padding: '10px 12px 4px' } },
        h('svg', { width, height, style: { display: 'block', cursor: 'crosshair' }, onClick: (event) => {
          const rect = event.currentTarget.getBoundingClientRect()
          const px = event.clientX - rect.left
          if (px >= left) onSeek(((px - left) / plotWidth) * total)
        } },
          measures.map((measure, index) => h('g', { key: 'm' + index },
            h('line', { x1: x(measure.start), x2: x(measure.start), y1: 8, y2: height - 16, stroke: tone.border, strokeWidth: 1 }),
            (index % 2 === 0) && h('text', { x: x(measure.start) + 3, y: 11, fill: tone.label2, fontSize: 8 }, measure.number))),
          pitchesOf(score).map((midi) => h('line', { key: 'p' + midi, x1: left, x2: width, y1: y(midi), y2: y(midi), stroke: midi % 12 === 0 ? tone.border2 : tone.border, strokeWidth: midi % 12 === 0 ? 0.8 : 0.35, opacity: midi % 12 === 0 ? 0.8 : 0.4 })),
          notes.map((event) => {
            const isSelectedPart = !selectedPart || event.partId === selectedPart
            return (event.pitches || []).map((pitch, index) => h('rect', {
              key: event.id + '-' + index,
              x: x(event.start), y: y(pitch.midi), width: Math.max(2, x(event.start + event.duration) - x(event.start) - 0.5), height: noteHeight,
              rx: 1.5, fill: colorOf(event.partId), opacity: event.id === selectedEvent ? 1 : isSelectedPart ? 0.85 : 0.22,
              stroke: event.id === selectedEvent ? '#fff' : 'none', strokeWidth: 1,
              onClick: (clickEvent) => { clickEvent.stopPropagation(); onSelectEvent(event.id) },
            }))
          }),
          h('line', { x1: x(position), x2: x(position), y1: 6, y2: height - 14, stroke: tone.brand, strokeWidth: 1.6 }),
        ))
    }

    function pitchesOf(score) {
      const set = new Set()
      for (const event of score?.events || []) for (const pitch of event.pitches || []) set.add(pitch.midi)
      return Array.from(set).sort((a, b) => a - b)
    }

    function PageView({ workId, page, pageCount, setPage, position, score }) {
      const measure = measureAt(score, position)
      return h('div', { style: { flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 } },
        h('div', { style: { ...STYLE.row, padding: '8px 12px', borderBottom: `1px solid ${tone.border}` } },
          h('button', { className: 'uss-btn small ghost', disabled: page <= 1, onClick: () => setPage(page - 1) }, '上一页'),
          h('span', { style: STYLE.subtle }, '第 ' + page + ' / ' + (pageCount || '?') + ' 页'),
          h('button', { className: 'uss-btn small ghost', disabled: page >= (pageCount || 1), onClick: () => setPage(page + 1) }, '下一页'),
          h('span', { style: { ...STYLE.subtle, marginLeft: 'auto' } }, measure ? '当前：第 ' + measure.number + ' 小节' : '')),
        h('div', { className: 'uss-scroll', style: { flex: 1, overflow: 'auto', padding: 14, background: 'var(--dsw-alias-bg-layer-2)' } },
          h('img', { src: `${API}/works/${workId}/page/${page}?dpi=150`, style: { width: '100%', maxWidth: 900, display: 'block', margin: '0 auto', background: '#fff', borderRadius: 6, boxShadow: '0 2px 18px rgba(0,0,0,.12)' } })))
    }

    function Inspector({ score, event, part, onPatch, onDelete, onSaveLyric, selectedPart }) {
      const [lyric, setLyric] = useState('')
      useEffect(() => { setLyric(event?.lyric || '') }, [event?.id, event?.lyric])
      if (!score) return null
      if (!event) {
        return h('div', { style: { width: 280, borderLeft: `1px solid ${tone.border}`, padding: 14, ...STYLE.subtle } },
          h('div', { style: STYLE.h2 }, '校对'),
          h('div', null, '在钢琴卷帘上点一个音符，这里可以改音高、时值、歌词，或删除它。'),
          h('div', { style: { marginTop: 14, ...STYLE.h2 } }, '识别质量'),
          h('div', null, '置信度：' + Math.round((score.meta?.confidence || 0) * 100) + '%'),
          h('div', null, '告警：' + (score.warnings?.length || 0) + ' · 小节问题：' + (score.issues?.length || 0)),
          score.warnings?.slice(0, 6).map((warning, index) => h('div', { key: index, style: { marginTop: 5, color: tone.warn } }, '· ' + warning.message)),
          (score.issues || []).slice(0, 6).map((issue, index) => h('div', { key: 'i' + index, style: { marginTop: 5 } }, '· ' + issue.message)),
        )
      }
      const pitches = event.pitches || []
      const transpose = (delta) => {
        const next = pitches.map((pitch) => ({ ...pitch, midi: Math.max(0, Math.min(127, pitch.midi + delta)) }))
        onPatch(event.id, { pitches: next })
      }
      return h('div', { className: 'uss-scroll', style: { width: 280, borderLeft: `1px solid ${tone.border}`, padding: 12, overflow: 'auto' } },
        h('div', { style: { ...STYLE.row, justifyContent: 'space-between' } },
          h('div', { style: STYLE.h2 }, '音符校对'),
          h('button', { className: 'uss-btn small ghost', onClick: () => onDelete(event.id) }, '删除')),
        h('div', { style: STYLE.subtle }, part ? part.name : '') ,
        h('div', { style: { ...STYLE.row, margin: '10px 0' } },
          h('div', { style: { flex: 1 } },
            h('div', { style: STYLE.subtle }, '音高'),
            h('div', { style: { fontSize: 21, fontWeight: 600, fontVariantNumeric: 'tabular-nums' } }, pitches.length ? pitches.map(pitchName).join(' + ') : '休止')),
          h('div', { style: STYLE.col },
            h('button', { className: 'uss-btn small', onClick: () => transpose(1) }, '♯ +1'),
            h('button', { className: 'uss-btn small', onClick: () => transpose(-1) }, '♭ -1'))),
        h('div', { style: { ...STYLE.row, margin: '8px 0' } },
          h('div', { style: STYLE.subtle }, '时值 ' + Number(event.duration).toFixed(2) + ' 拍'),
          h('button', { className: 'uss-btn small ghost', onClick: () => onPatch(event.id, { duration: event.duration * 2 }) }, '×2'),
          h('button', { className: 'uss-btn small ghost', onClick: () => onPatch(event.id, { duration: event.duration / 2 }) }, '÷2')),
        h('div', { style: { marginTop: 12 } },
          h('div', { style: STYLE.subtle, marginBottom: 4 }, '歌词'),
          h('input', { className: 'uss-input', style: { width: '100%' }, value: lyric, onChange: (changeEvent) => setLyric(changeEvent.target.value) }),
          h('button', { className: 'uss-btn small', style: { marginTop: 6 }, onClick: () => onSaveLyric(event.id, lyric) }, '保存歌词')),
        h('div', { style: { marginTop: 14, ...STYLE.h2 } }, '来源'),
        h('div', { style: STYLE.subtle }, '第 ' + (event.page || '?') + ' 页 · 小节 ' + (score.measures.find((m) => m.index === event.measure)?.number || '?') + ' · 声部 ' + (event.voice || 1)),
        h('div', { style: STYLE.subtle }, '置信度 ' + Math.round((event.confidence || 0) * 100) + '% · 起点 ' + Number(event.start).toFixed(2) + ' 拍'))
    }

    function LyricsPanel({ score, onSaveLyric }) {
      const [filter, setFilter] = useState('')
      const events = useMemo(() => (score?.events || []).filter((event) => event.kind === 'note' && event.lyric), [score])
      const filtered = filter ? events.filter((event) => event.lyric.includes(filter)) : events
      return h('div', { className: 'uss-scroll', style: { flex: 1, padding: 14, overflow: 'auto' } },
        h('div', { style: { ...STYLE.row, marginBottom: 10 } },
          h('input', { className: 'uss-input', placeholder: '搜索歌词…', value: filter, onChange: (event) => setFilter(event.target.value), style: { width: 220 } }),
          h('span', { style: STYLE.subtle }, filtered.length + ' 条歌词（可逐字修改；少数民族语言/转写也可直接改）')),
        h('div', { className: 'uss-card', style: { overflow: 'hidden' } },
          filtered.slice(0, 1200).map((event, index) => {
            const part = score.parts.find((p) => p.id === event.partId)
            const measure = score.measures.find((m) => m.index === event.measure)
            return h('div', { key: event.id, className: 'uss-note-row', style: { display: 'grid', gridTemplateColumns: '70px 90px 120px 1fr', gap: 8, padding: '5px 10px', borderTop: index ? `1px solid ${tone.border}` : 'none', alignItems: 'center' } },
              h('span', { style: STYLE.subtle }, '第 ' + (measure?.number || '?') + ' 小节'),
              h('span', { style: STYLE.subtle }, part?.name || ''),
              h('span', { style: STYLE.subtle }, event.pitches?.map(pitchName).join('+') || ''),
              h('input', {
                className: 'uss-input', defaultValue: event.lyric, style: { height: 26, fontSize: 12 },
                onBlur: (changeEvent) => { if (changeEvent.target.value !== event.lyric) onSaveLyric(event.id, changeEvent.target.value) },
              }))
          })))
    }

    function SettingsPanel({ status }) {
      return h('div', { className: 'uss-scroll', style: { flex: 1, padding: 20, overflow: 'auto' } },
        h('div', { className: 'uss-card', style: { padding: 16, maxWidth: 720 } },
          h('div', { style: STYLE.h2 }, '识别引擎'),
          h('div', { style: STYLE.subtle }, '矢量优先引擎：直接读取 PDF 里的五线谱几何与音乐字体（SMuFL / Sibelius Opus），不需要把整页当图片猜。图片文件会走同一套谱线与音符检测。'),
          h('div', { style: { ...STYLE.row, marginTop: 10 } },
            h('span', { style: STYLE.badge }, status?.pythonExists === false ? 'Python 路径待确认' : 'Python 已就绪'),
            h('span', { style: STYLE.badge }, '数据目录：' + (status?.dataDir || '—'))),
          h('div', { style: { ...STYLE.subtle, marginTop: 8 } }, '如需更换 Python 解释器，在插件设置 config.pythonPath 填入绝对路径后重启 Harness。')))
    }

    /* ------------------------------------------------------------ app view */

    function Studio() {
      const [screen, setScreen] = useState('home')
      const [works, setWorks] = useState([])
      const [work, setWork] = useState(null)
      const [score, setScore] = useState(null)
      const [status, setStatus] = useState(null)
      const [busy, setBusy] = useState(false)
      const [worksLoading, setWorksLoading] = useState(true)
      const [error, setError] = useState(null)
      const [view, setView] = useState('roll')
      const [tab, setTab] = useState('roll')
      const [page, setPage] = useState(1)
      const [selectedPart, setSelectedPart] = useState(null)
      const [selectedEvent, setSelectedEvent] = useState(null)
      const [mixer, setMixer] = useState({})
      const [tempo, setTempo] = useState(1)
      const [playing, setPlaying] = useState(false)
      const [position, setPosition] = useState(0)
      const [loop, setLoop] = useState({ enabled: false, start: 0, end: 0 })
      const playerRef = useRef(null)
      const rafRef = useRef(null)
      const positionRef = useRef(0)

      if (!playerRef.current) playerRef.current = new ScorePlayer()
      if (typeof window !== 'undefined') window.__ussPlayer = playerRef.current

      const refresh = useCallback(async () => {
        setWorksLoading(true)
        try {
          const result = await api('/works')
          setWorks(result.works || [])
        } catch (refreshError) { setError(refreshError.message)
        } finally { setWorksLoading(false) }
      }, [])

      useEffect(() => {
        refresh()
        api('/status').then(setStatus).catch(() => {})
        return () => {
          if (rafRef.current) cancelAnimationFrame(rafRef.current)
          playerRef.current?.stop()
        }
      }, [refresh])

      useEffect(() => {
        const player = playerRef.current
        player.onTick = (quarter) => { positionRef.current = quarter }
        return () => { if (player) player.onTick = null }
      }, [])

      useEffect(() => {
        if (!playing) return
        const tick = () => {
          const value = playerRef.current?.currentQuarter() || 0
          setPosition(value)
          rafRef.current = requestAnimationFrame(tick)
        }
        rafRef.current = requestAnimationFrame(tick)
        return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current) }
      }, [playing])

      const loadWork = useCallback(async (id) => {
        setError(null); setBusy(true); setWork(null); setScore(null)
        try {
          const result = await api('/works/' + id)
          const meta = result.work
          setWork(meta)
          setPage(1)
          setScreen('workspace')
          if (meta.status === 'ready') {
            const scoreResult = await api('/works/' + id + '/score')
            setScore(scoreResult.score)
            const nextMixer = {}
            for (const part of scoreResult.score.parts) nextMixer[part.id] = { mute: false, solo: false, volume: 1 }
            setMixer(nextMixer)
            setSelectedPart(scoreResult.score.parts[0]?.id || null)
            playerRef.current.load(scoreResult.score)
            playerRef.current.setMixer(nextMixer)
            setPosition(0)
            setPlaying(false)
          } else if (meta.status === 'imported' || meta.status === 'failed') {
            setBusy(false)
            setScreen('workspace')
          }
        } catch (loadError) { setError(loadError.message) } finally { setBusy(false) }
      }, [])

      const upload = useCallback(async (file) => {
        setBusy(true); setError(null)
        try {
          const result = await api('/import?filename=' + encodeURIComponent(file.name), { method: 'POST', body: file })
          const meta = result.work
          setWork(meta)
          setScreen('workspace')
          setBusy(false)
          await recognize(meta.id)
          await refresh()
        } catch (uploadError) { setBusy(false); setError(uploadError.message) }
      }, [refresh])

      const recognize = useCallback(async (id) => {
        setBusy(true); setError(null)
        try {
          await api('/works/' + id + '/recognize', { method: 'POST', body: JSON.stringify({ engine: 'vector' }), headers: { 'content-type': 'application/json' } })
          const result = await api('/works/' + id + '/score')
          setScore(result.score)
          const meta = await api('/works/' + id)
          setWork(meta.work)
          const nextMixer = {}
          for (const part of result.score.parts) nextMixer[part.id] = { mute: false, solo: false, volume: 1 }
          setMixer(nextMixer)
          setSelectedPart(result.score.parts[0]?.id || null)
          playerRef.current.load(result.score)
          playerRef.current.setMixer(nextMixer)
          setPosition(0)
          setPage(1)
          await refresh()
        } catch (recognizeError) { setError(recognizeError.message) } finally { setBusy(false) }
      }, [refresh])

      const patch = useCallback(async (ops) => {
        if (!work) return
        try {
          const result = await api('/works/' + work.id + '/patch', {
            method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ops }),
          })
          setScore(result.score)
          playerRef.current.load(result.score)
          playerRef.current.setMixer(mixer)
          if (playing) playerRef.current.play()
        } catch (patchError) { setError(patchError.message) }
      }, [work, mixer, playing])

      const patchPart = (partId, patchValue) => {
        setScore((prev) => prev ? { ...prev, parts: prev.parts.map((part) => part.id === partId ? { ...part, ...patchValue } : part) } : prev)
        const ops = [{ op: 'part', partId, patch: patchValue }]
        if (patchValue.name !== undefined || patchValue.instrument !== undefined) patch(ops)
      }

      const practicePreset = (kind) => {
        if (!score) return
        const next = { ...mixer }
        const ids = score.parts.map((part) => part.id)
        for (const id of ids) next[id] = { ...(next[id] || { volume: 1 }), mute: false, solo: false, volume: 1 }
        if (kind === 'solo-selected' && selectedPart) {
          for (const id of ids) next[id].mute = id !== selectedPart
        } else if (kind === 'mute' && selectedPart) {
          next[selectedPart].mute = true
        } else if (kind === 'accent' && selectedPart) {
          for (const id of ids) next[id].volume = id === selectedPart ? 1.15 : 0.35
        }
        setMixer(next)
        playerRef.current.setMixer(next)
      }

      const applyTempo = (value) => {
        setTempo(value)
        playerRef.current.setTempo(value * 100)
      }

      const applyLoop = (value) => {
        setLoop(value)
        playerRef.current.setLoop(value)
      }

      const playPause = () => {
        const player = playerRef.current
        if (!score) return
        if (playing) { player.pause(); setPlaying(false) }
        else { player.play(); setPlaying(true) }
      }

      const stop = () => { playerRef.current.stop(); setPlaying(false); setPosition(0) }
      const seek = (quarter) => { playerRef.current.seek(quarter); setPosition(quarter) }

      useEffect(() => {
        if (!score || !selectedPart) return
        // when a part is selected, keep its staff page roughly in view
      }, [selectedPart, score])

      const currentEvent = useMemo(() => score?.events.find((event) => event.id === selectedEvent) || null, [score, selectedEvent])
      const currentPart = useMemo(() => score?.parts.find((part) => part.id === selectedPart) || null, [score, selectedPart])
      const ensemble = score?.ensemble || work?.ensemble
      const isChoir = ensemble?.kind === 'choir'
      const isPiano = ensemble?.kind === 'piano' || (score?.parts || []).some((part) => part.role === 'piano')

      const closePanel = () => { stop(); studioStore.set(false) }
      const backHome = () => { stop(); setScreen('home'); refresh() }

      const header = h('header', { className: 'uss-head' },
        h('button', { className: 'uss-close', onClick: closePanel, title: '关闭（Esc）' },
          h(Icon, { name: 'close' }), '关闭'),
        h('button', { className: 'uss-btn small ghost', onClick: backHome }, '作品'),
        h('span', { className: 'divider' }),
        h('div', { className: 'uss-brand' },
          h('b', null, work?.title || '未命名乐谱'),
          h('span', null, [
            ensemble?.label || null,
            score ? score.parts.length + ' 声部' : null,
            score ? score.measures.length + ' 小节' : null,
            score ? '置信度 ' + Math.round((score.meta?.confidence || 0) * 100) + '%' : null,
          ].filter(Boolean).join('  ·  '))),
        h('span', { style: { flex: 1 } }),
        score && h('div', { className: 'uss-seg' },
          h('button', { className: tab === 'roll' ? 'on' : '', onClick: () => setTab('roll') }, '钢琴卷帘'),
          h('button', { className: tab === 'page' ? 'on' : '', onClick: () => setTab('page') }, '原谱'),
          h('button', { className: tab === 'lyrics' ? 'on' : '', onClick: () => setTab('lyrics') }, '歌词')),
        h('button', { className: 'uss-btn small', onClick: () => work && recognize(work.id), disabled: busy },
          busy ? '识别中…' : '重新识别'),
        h('a', { className: 'uss-btn small', href: `${API}/works/${work?.id}/download?format=musicxml`, target: '_blank', rel: 'noreferrer' }, 'MusicXML'),
        h('a', { className: 'uss-btn small', href: `${API}/works/${work?.id}/download?format=midi`, target: '_blank', rel: 'noreferrer' }, 'MIDI'))

      if (screen === 'home') {
        return h('div', { className: 'uss-root uss-cover', role: 'dialog', 'aria-label': '乐谱工作室' },
          h('style', null, css),
          h('header', { className: 'uss-head' },
            h('button', { className: 'uss-close', onClick: closePanel, title: '关闭（Esc）' },
              h(Icon, { name: 'close' }), '关闭'),
            h('span', { className: 'divider' }),
            h('div', { className: 'uss-brand' },
              h('b', null, '乐谱工作室'),
              h('span', null, 'Universal Score Studio · 五线谱识别')),
            h('span', { style: { flex: 1 } }),
            h('span', { style: { fontSize: 11.5, color: tone.label2 } },
              h('span', { className: 'uss-kbd' }, 'Esc'), ' 关闭')),
          h(Home, { onOpen: loadWork, onUpload: upload, works, busy, loading: worksLoading, refresh }),
          error && h('div', { style: { padding: '8px 20px', color: tone.error, borderTop: `1px solid ${tone.border}`, fontSize: 12 } }, error))
      }

      return h('div', { className: 'uss-root uss-cover', role: 'dialog', 'aria-label': '乐谱工作室' },
        h('style', null, css),
        header,
        busy && h('div', { style: { padding: '6px 18px', color: tone.brand, borderBottom: `1px solid ${tone.border}`, fontSize: 11.5 } }, '正在识别乐谱：解析五线谱、声部、音符、歌词并生成 MusicXML / MIDI…'),
        error && h('div', { style: { padding: '8px 18px', color: tone.error, borderBottom: `1px solid ${tone.border}`, fontSize: 12 } }, error),
        score
          ? h('div', { style: { flex: 1, display: 'flex', minHeight: 0 } },
            h(PartsPanel, { score, workId: work.id, mixer, setMixer: (value) => { setMixer(value); playerRef.current.setMixer(value) }, selectedPart, setSelectedPart, onRename: (id, name) => patchPart(id, { name }), onInstrument: (id, instrument) => patchPart(id, { instrument }), practicePreset, ensemble }),
            h('div', { style: { flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 } },
              tab === 'roll' && h(PianoRoll, { score, selectedPart, onSelectEvent: setSelectedEvent, selectedEvent, position, onSeek: seek }),
              tab === 'page' && h(PageView, { workId: work.id, page, pageCount: work.pages || score.pageCount, setPage, position, score }),
              tab === 'lyrics' && h(LyricsPanel, { score, onSaveLyric: (id, lyric) => patch([{ op: 'event', eventId: id, patch: { lyric } }]) }),
              h(Transport, { score, player: playerRef.current, position, playing, tempo, setTempo: applyTempo, loop, setLoop: applyLoop, onSeek: seek, onPlayPause: playPause, onStop: stop })),
            h(Inspector, { score, event: currentEvent, part: currentPart, onPatch: (id, patchValue) => patch([{ op: 'event', eventId: id, patch: patchValue }]), onDelete: (id) => { patch([{ op: 'delete-event', eventId: id }]); setSelectedEvent(null) }, onSaveLyric: (id, lyric) => patch([{ op: 'event', eventId: id, patch: { lyric } }]), selectedPart }))
          : h('div', { style: { flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', flexDirection: 'column', gap: 10 } },
            h('div', { style: STYLE.subtle }, work?.status === 'failed' ? ('识别失败：' + (work.error || '')) : '还没有识别结果'),
            h('button', { className: 'uss-btn primary', onClick: () => work && recognize(work.id), disabled: busy }, '开始识别')))
    }

    /* ------------------------------------------------------- sidebar entry */

    function mountSidebarEntry() {
      for (const node of document.querySelectorAll('[data-uss-entry]')) node.remove()
      const entry = document.createElement('button')
      entry.type = 'button'
      entry.setAttribute('data-uss-entry', '1')
      entry.setAttribute('aria-label', '通用乐谱工作室')
      entry.setAttribute('title', 'Universal Score Studio · 识谱、校对、分声部播放')
      entry.innerHTML = '<span style="display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;margin-right:8px">' +
        '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><path d="M2 13V5.5M5 13V3M8 13V7M11 13V4.5"/><circle cx="13" cy="10.5" r="1.6"/><path d="M13 10.5V6"/></svg></span>' +
        '<span>乐谱工作室</span>'
      entry.style.cssText = 'display:flex;align-items:center;width:100%;height:32px;padding:0 10px;margin:2px 0;border:none;border-radius:7px;background:transparent;color:var(--dsw-alias-label-secondary);font-family:inherit;font-size:13px;cursor:pointer;text-align:left'
      const applyState = (open) => {
        entry.style.cssText = 'display:flex;align-items:center;width:100%;height:32px;padding:0 10px;margin:2px 0;border:none;border-radius:7px;' +
          'font-family:inherit;font-size:13px;cursor:pointer;text-align:left;' +
          (open
            ? 'background:color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, transparent);color:var(--dsw-alias-brand-primary)'
            : 'background:transparent;color:var(--dsw-alias-label-secondary)')
      }
      applyState(studioStore.open)
      entry.onmouseenter = () => {
        if (studioStore.open) return
        entry.style.background = 'var(--dsw-alias-bg-layer-2)'
        entry.style.color = 'var(--dsw-alias-label-primary)'
      }
      entry.onmouseleave = () => applyState(studioStore.open)
      entry.onclick = () => studioStore.toggle()
      const unsubscribe = studioStore.subscribe(applyState)

      let root
      const place = () => {
        const column = document.querySelector('[data-pane="sidebar"], [class*="sidebarCol"]')
        if (!column) return false
        root = column.querySelector('[class*="logoRow"]')?.parentElement || column.firstElementChild
        if (!root) return false
        if (entry.parentElement !== root) {
          const anchor = Array.from(root.children).find((child) => child.tagName === 'BUTTON')
          if (anchor) root.insertBefore(entry, anchor.nextElementSibling)
          else root.appendChild(entry)
        }
        return true
      }
      const observer = new MutationObserver(() => {
        if (!entry.isConnected) place()
      })
      place()
      observer.observe(document.body, { childList: true, subtree: true })
      return () => { observer.disconnect(); unsubscribe(); entry.remove() }
    }

    /* ------------------------------------------------------------- register */

    return {
      inject: ['slots'],
      apply(ctx) {
        if (typeof window !== 'undefined') { window.__ussApply = (window.__ussApply || 0) + 1; window.__ussSlotInjected = true }
        ctx.effect(() => mountSidebarEntry(), 'score-studio: sidebar entry')
        ctx.effect(() => {
          const onKey = (event) => {
            if (event.key !== 'Escape' || !studioStore.open) return
            const target = event.target
            const tag = String((target && target.tagName) || '').toLowerCase()
            if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
                (target && target.isContentEditable)) return
            event.stopPropagation()
            studioStore.set(false)
          }
          window.addEventListener('keydown', onKey)
          return () => window.removeEventListener('keydown', onKey)
        }, 'score-studio: escape to close')
        ctx.slots.inject('shell.overlay', () => {
          if (typeof window !== 'undefined') window.__ussSlotCallback = true
          return ctx.slots.register({ name: 'shell.overlay', id: 'score-studio-overlay', label: 'Universal Score Studio' }, function Overlay() {
            const [open, setOpen] = useState(studioStore.open)
            useEffect(() => studioStore.subscribe(setOpen), [])
            if (!open) return null
            return h(Studio)
          })
        })
      },
    }
  },
})















