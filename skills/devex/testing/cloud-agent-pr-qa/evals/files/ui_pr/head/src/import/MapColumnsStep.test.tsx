import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { MapColumnsStep } from './MapColumnsStep';

vi.mock('./detectColumns', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./detectColumns')>()),
  detectColumns: vi.fn(() => ({ name: 'Obligation', dueDate: 'Deadline' })),
}));

const props = {
  columns: ['Obligation', 'Deadline', 'Due'],
  mapping: { name: 'Obligation', dueDate: 'Deadline' },
  onBack: vi.fn(),
  onImport: vi.fn(),
};

test('keeps a manual mapping when the step re-renders', () => {
  const onMappingChange = vi.fn();
  const { rerender } = render(<MapColumnsStep {...props} onMappingChange={onMappingChange} />);
  fireEvent.change(screen.getByLabelText('Due date'), { target: { value: 'Due' } });
  onMappingChange.mockClear();
  rerender(<MapColumnsStep {...props} mapping={{ name: 'Obligation', dueDate: 'Due' }} onMappingChange={onMappingChange} />);
  expect(onMappingChange).not.toHaveBeenCalled();
});

test('reset puts the detected mapping back', () => {
  const onMappingChange = vi.fn();
  render(<MapColumnsStep {...props} onMappingChange={onMappingChange} />);
  fireEvent.change(screen.getByLabelText('Due date'), { target: { value: 'Due' } });
  fireEvent.click(screen.getByRole('button', { name: 'Reset to detected columns' }));
  expect(onMappingChange).toHaveBeenLastCalledWith({ name: 'Obligation', dueDate: 'Deadline' });
});

test('says which required column is missing', () => {
  render(<MapColumnsStep {...props} mapping={{ name: 'Obligation' }} onMappingChange={vi.fn()} />);
  expect(screen.getByRole('alert')).toHaveTextContent('Map the Due date column to continue.');
});
