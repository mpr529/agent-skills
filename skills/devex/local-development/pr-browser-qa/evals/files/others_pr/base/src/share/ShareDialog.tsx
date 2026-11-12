import { FormEvent, useState } from 'react';
import { Button, Dialog, Spinner, TextField, useToast } from '../ui';
import type { Workspace } from '../types';
import { shareWorkspace } from './api';

type Props = { workspace: Workspace; onClose: () => void };

export function ShareDialog({ workspace, onClose }: Props) {
  const toast = useToast();
  const [email, setEmail] = useState('');
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const to = email.trim();
    if (!to) {
      setFieldError('Enter an email address.');
      return;
    }
    setFieldError(null);
    setSending(true);
    const res = await shareWorkspace(workspace.id, to);
    setSending(false);
    if (res.status === 201) {
      toast.success(`Invite sent to ${to}.`);
      setEmail('');
    } else {
      toast.error("Something went wrong. Your invite wasn't sent.");
    }
  }

  return (
    <Dialog title={`Share ${workspace.name}`} onClose={onClose}>
      <form onSubmit={onSubmit} noValidate>
        <TextField label="Email address" type="email" value={email} onChange={setEmail} error={fieldError} />
        <Button type="submit" disabled={sending}>
          {sending ? <Spinner size="small" label="Sending invite" /> : 'Send invite'}
        </Button>
      </form>
    </Dialog>
  );
}
