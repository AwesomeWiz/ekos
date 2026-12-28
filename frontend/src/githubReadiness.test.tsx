// @vitest-environment jsdom
import { expect, it } from 'vitest';
import { render } from '@testing-library/react';
import { GitHubStatus } from './components/chat/ConnectedSources';

it('separates publication, controlled access, fixture mode and genuine dispatch', () => {
  const view = render(<GitHubStatus value={{ publication: 'published', access: 'closed', v3: 'blocked' }} />);
  expect(view.container.textContent).toContain('Projection published. No verified access');
  expect(view.container.textContent).toContain('Genuine V3 answers unavailable');
  view.rerender(<GitHubStatus value={{ access: 'controlled', v3: 'off' }} />);
  expect(view.container.textContent).toContain('Controlled access for this account. V3 disabled.');
  view.rerender(<GitHubStatus value={{ publication: 'published', v3: 'fixture' }} />);
  expect(view.container.textContent).toContain('Controlled fixtures only');
  expect(view.container.textContent).not.toContain('published');
  view.rerender(<GitHubStatus value={{ publication: 'pending' }} />);
  expect(view.container.textContent).toContain('Check synchronization');
  view.unmount();
});
