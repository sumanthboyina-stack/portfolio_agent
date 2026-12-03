import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import { api } from '@/api/client';
import { ApiError } from '@/api/errors';

// Mirrors api/schemas/public.py::AccessRequestIn (the server re-validates everything).
export const accessRequestSchema = z.object({
  name: z.string().trim().min(1, 'Name is required.').max(100, 'Name is too long.'),
  email: z.string().trim().min(1, 'Email is required.').max(254).email('Enter a valid email address.'),
  message: z.string().max(1000, 'Keep it under 1,000 characters.').optional(),
});
export type AccessRequestForm = z.infer<typeof accessRequestSchema>;

export function RegisterDialog({ onClose }: { onClose: () => void }) {
  const { register, handleSubmit, formState } = useForm<AccessRequestForm>({
    resolver: zodResolver(accessRequestSchema),
  });
  const first = useRef<HTMLInputElement | null>(null);
  const send = useMutation({
    mutationFn: (v: AccessRequestForm) =>
      api.post<{ status: string }>('/public/access-requests', {
        name: v.name,
        email: v.email,
        message: v.message ?? '',
      }),
  });
  useEffect(() => {
    first.current?.focus();
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [onClose]);

  const nameReg = register('name');
  const err = send.error instanceof ApiError ? send.error : null;
  return (
    <div className="overlay" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="reg-title">
        <h2 id="reg-title">First time user? Register</h2>
        {send.isSuccess ? (
          <>
            <p className="alert success" role="status">
              Request sent — an admin will follow up once it&apos;s reviewed.
            </p>
            <div className="actions">
              <button className="btn" onClick={onClose}>
                Close
              </button>
            </div>
          </>
        ) : (
          <form onSubmit={(e) => void handleSubmit((v) => send.mutate(v))(e)} noValidate>
            <div className="field">
              <label htmlFor="reg-name">Name</label>
              <input
                id="reg-name"
                autoComplete="name"
                {...nameReg}
                ref={(el) => {
                  nameReg.ref(el);
                  first.current = el;
                }}
              />
              {formState.errors.name && <span className="err">{formState.errors.name.message}</span>}
            </div>
            <div className="field">
              <label htmlFor="reg-email">Email</label>
              <input id="reg-email" type="email" autoComplete="email" {...register('email')} />
              {formState.errors.email && <span className="err">{formState.errors.email.message}</span>}
            </div>
            <div className="field">
              <label htmlFor="reg-msg">What would you like access for? (optional)</label>
              <textarea id="reg-msg" rows={3} {...register('message')} />
              {formState.errors.message && <span className="err">{formState.errors.message.message}</span>}
            </div>
            {err && (
              <p className="alert error" role="alert">
                {err.isRateLimited ? 'Too many requests. Try again later.' : 'Something went wrong. Please try again.'}
              </p>
            )}
            <div className="actions">
              <button type="button" className="btn" onClick={onClose}>
                Cancel
              </button>
              <button type="submit" className="btn primary" disabled={send.isPending}>
                Request access
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
