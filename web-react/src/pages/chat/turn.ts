import type { ChatEvent, PlanView, PredictionData } from './stream';

export interface Step {
  kind: 'info' | 'tool' | 'result' | 'warn';
  text: string;
}
export interface LivePrediction {
  ticker: string;
  elapsed: number | null;
  model: string | null;
  data: PredictionData;
  saved: number;
  changedFrom: string | null;
}
export interface TurnState {
  phase: 'streaming' | 'done' | 'error';
  steps: Step[];
  answer: string;
  plans: PlanView[];
  predictions: LivePrediction[];
  model: string | null;
  error: string | null;
}

export const newTurn = (): TurnState => ({
  phase: 'streaming',
  steps: [],
  answer: '',
  plans: [],
  predictions: [],
  model: null,
  error: null,
});

/** The pure state machine behind the live reply. `token.reset` drops what streamed (a tool call followed: it was not the answer). */
export function applyEvent(s: TurnState, e: ChatEvent): TurnState {
  switch (e.type) {
    case 'plan':
      return { ...s, plans: [...s.plans, e.plan], answer: '' }; // a new ticker starts: its deliberation streams fresh
    case 'step':
      return { ...s, steps: [...s.steps, { kind: e.kind, text: e.text }] };
    case 'token':
      return { ...s, answer: e.reset ? '' : s.answer + e.text };
    case 'prediction':
      return {
        ...s,
        model: e.model ?? s.model,
        predictions: [
          ...s.predictions,
          {
            ticker: e.ticker,
            elapsed: e.elapsed,
            model: e.model,
            data: { ...e.prediction, ticker: e.ticker },
            saved: e.saved,
            changedFrom: e.changedFrom,
          },
        ],
      };
    case 'done':
      return { ...s, phase: 'done', answer: e.content ?? s.answer, model: e.model ?? s.model };
    case 'error':
      return { ...s, phase: 'error', error: e.message };
  }
}
