const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const app = fs.readFileSync(path.join(__dirname, '../interfaces/voice_web/app.js'), 'utf8');
const source = app.slice(app.indexOf('class PcmPlayer {'), app.indexOf('\nfunction wavBlob('));

function setup() {
  const contexts = [];
  class Context {
    constructor(options) {
      Object.assign(this, { options, state: 'suspended', currentTime: 1, sampleRate: 48000, destination: {}, nodes: [], closes: 0 });
      contexts.push(this);
    }
    resume() { this.state = 'running'; return Promise.resolve(); }
    close() { this.closes++; this.state = 'closed'; return Promise.resolve(); }
    createGain() { return { gain: { value: 1 }, connect() {}, disconnect() {} }; }
    createBuffer(channels, length, rate) {
      const samples = new Float32Array(length);
      return { duration: length / rate, getChannelData: () => samples };
    }
    createBufferSource() {
      const node = { connect() {}, disconnect() {}, start(when) { this.when = when; this.started = true; }, stop() { this.stopped = true; } };
      this.nodes.push(node); return node;
    }
  }
  const sandbox = vm.createContext({ window: { AudioContext: Context }, volume: { value: '70' }, document: { body: { classList: { add() {} } } }, idle() {} });
  vm.runInContext(source + '\nglobalThis.Player = PcmPlayer;', sandbox);
  return { Player: sandbox.Player, contexts };
}

function pcm() {
  const bytes = new Uint8Array(12);
  const samples = [12000, -16000, 3000, -7000];
  samples.forEach((sample, index) => new DataView(bytes.buffer).setInt16(index * 2 + 2, sample, true));
  return { bytes: bytes.subarray(2, 10), samples };
}

test('silent output starts before PCM; first speech sample follows one startup guard intact', async () => {
  const { Player, contexts } = setup();
  const player = new Player(); await player.resume();
  const context = contexts[0], primer = context.nodes[0];
  assert.equal(primer.loop, true); assert.equal(primer.started, true);
  assert.ok(primer.buffer.getChannelData(0).every(value => value === 0));
  const { bytes, samples } = pcm();
  player.push(bytes, 24000, 0.9); player.push(bytes, 24000, 0.9);
  const first = context.nodes[1], second = context.nodes[2];
  const values = first.buffer.getChannelData(0);
  assert.equal(values.length, 12000 + samples.length);
  assert.ok(values.slice(0, 12000).every(value => value === 0));
  samples.forEach((value, index) => assert.ok(Math.abs(values[12000 + index] - value / 32768 * 0.9) < 1e-7));
  assert.equal(second.buffer.getChannelData(0).length, samples.length);
  assert.equal(second.when, first.when + first.buffer.duration);
});

test('generation completion drains all scheduled speech before releasing the primer', async () => {
  const { Player, contexts } = setup(); const player = new Player(); await player.resume();
  player.push(pcm().bytes, 24000, 1); player.push(pcm().bytes, 24000, 1);
  const [primer, first, last] = contexts[0].nodes;
  player.finish(); assert.ok(!primer.stopped); assert.equal(player.sources.size, 2);
  first.onended(); assert.ok(!primer.stopped);
  last.onended(); assert.equal(primer.stopped, true); assert.equal(player.sources.size, 0);
  assert.equal(contexts[0].closes, 0);
});

test('stop cancels speech and silent output; next request reuses the context', async () => {
  const { Player, contexts } = setup(); const first = new Player(); await first.resume();
  first.push(pcm().bytes, 24000, 1); first.stop();
  assert.ok(contexts[0].nodes.every(node => node.stopped));
  const second = new Player(); await second.resume();
  assert.equal(contexts.length, 1); assert.equal(first.context, second.context);
  second.stop(); Player.closeContext(); assert.equal(contexts[0].closes, 1);
});

test('an aborted asynchronous resume cannot restart the silent source', async () => {
  const { Player, contexts } = setup(); const player = new Player();
  let release;
  contexts[0].resume = () => new Promise(resolve => { release = resolve; });
  const pending = player.resume(); player.stop(); release(); await pending;
  player.push(pcm().bytes, 24000, 1);
  assert.equal(contexts[0].nodes.length, 0);
});
