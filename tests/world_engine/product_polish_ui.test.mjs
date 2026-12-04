import assert from 'node:assert/strict';
import test from 'node:test';
import { getInitialDrawerState, resolveDrawerState } from '../../src/world/layoutHelpers.ts';
import { buildShareUrl, parseInitialUrlState } from '../../src/world/urlState.ts';

test('getInitialDrawerState leaves map spacious on laptop viewports without ?site=', () => {
  const laptop = getInitialDrawerState(true, false);
  assert.deepEqual(laptop, { leftOpen: true, dossierOpen: false, dockBoth: false });

  const sharedSiteLaptop = getInitialDrawerState(true, true);
  assert.deepEqual(sharedSiteLaptop, { leftOpen: false, dossierOpen: true, dockBoth: false });

  const ultrawide = getInitialDrawerState(false, false);
  assert.deepEqual(ultrawide, { leftOpen: true, dossierOpen: true, dockBoth: true });
});

test('resolveDrawerState enforces single-drawer rule on compact screens unless dockBoth is active', () => {
  let state = getInitialDrawerState(true, false);

  // Opening right Site Dossier auto-closes left rail on compact viewport
  state = resolveDrawerState('open-dossier', state, true);
  assert.equal(state.dossierOpen, true);
  assert.equal(state.leftOpen, false);

  // Opening left rail auto-closes right Site Dossier on compact viewport
  state = resolveDrawerState('open-left', state, true);
  assert.equal(state.leftOpen, true);
  assert.equal(state.dossierOpen, false);

  // Explicit Dock Both allows both panels simultaneously
  state = resolveDrawerState('toggle-dock-both', state, true);
  assert.deepEqual(state, { leftOpen: true, dossierOpen: true, dockBoth: true });

  // Disabling Dock Both on compact collapses back to single drawer
  state = resolveDrawerState('toggle-dock-both', state, true);
  assert.deepEqual(state, { leftOpen: false, dossierOpen: true, dockBoth: false });
});

test('urlState roundtrips ?project= deep links cleanly', () => {
  const prevWindow = globalThis.window;
  try {
    globalThis.window = {
      location: {
        href: 'http://127.0.0.1:5180/world.html?project=proj_abc123&site=-79.39840,43.70680',
        search: '?project=proj_abc123&site=-79.39840,43.70680',
      },
      history: { replaceState() {} },
    };

    const parsed = parseInitialUrlState();
    assert.equal(parsed.project, 'proj_abc123');
    assert.deepEqual(parsed.site, { lon: -79.3984, lat: 43.7068 });

    const serialized = buildShareUrl({
      tab: 'applications',
      layout: '2d',
      pipelineView: 'apps',
      site: { lon: -79.3984, lat: 43.7068 },
      status: 'Under Review',
      ward: '',
      appType: '',
      choro: 'none',
      project: 'proj_abc123',
    });
    assert.ok(serialized.includes('project=proj_abc123'));
    assert.ok(serialized.includes('site=-79.39840%2C43.70680'));
  } finally {
    globalThis.window = prevWindow;
  }
});
