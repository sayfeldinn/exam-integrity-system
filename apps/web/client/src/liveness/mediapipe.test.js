import assert from 'node:assert/strict';
import test from 'node:test';

import { isSoftwareRendererName } from './mediapipe.js';

test('software WebGL renderer names skip the GPU delegate', () => {
  for (const name of [
    'Google SwiftShader',
    'ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)))',
    'llvmpipe (LLVM 18.1.8, 256 bits)',
    'Microsoft Basic Render Driver',
  ]) {
    assert.equal(isSoftwareRendererName(name), true, name);
  }
});

test('hardware WebGL renderer names keep the GPU delegate', () => {
  for (const name of [
    'ANGLE (Intel, Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0)',
    'ANGLE (NVIDIA, NVIDIA GeForce RTX 3060)',
    'Apple M2',
    '',
    null,
  ]) {
    assert.equal(isSoftwareRendererName(name), false, String(name));
  }
});
