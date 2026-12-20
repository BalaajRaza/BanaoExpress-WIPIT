import { useEffect, useRef, useState } from 'react';
import { Task } from '../types';
import { API_BASE, ApiError, api } from '../services/api';

export interface SSEEventData {
  type: string;
  data: any;
  event_id?: number;
  project_id?: string;
  timestamp: Date;
}

export interface UseSSECallbacks {
  onTaskUpdated?: (task: Task) => void;
  onTaskCreated?: (task: Task) => void;
  onTaskDeleted?: (data: { id: string }) => void;
  onCommitProcessed?: (data: any) => void;
  onReconciliation?: (data: any) => void;
  onReviewNeeded?: (data: any) => void;
  onJobProgress?: (data: any) => void;
  onJobFinished?: (data: any) => void;
  onJobFailed?: (data: any) => void;
  onEvent?: (event: SSEEventData) => void;
}

/** `accessToken`: the signed-in session. No stream is opened without one (it would only be refused with 401s). */
export function useSSE(callbacks?: UseSSECallbacks, accessToken?: string | null) {
  const [isConnected, setIsConnected] = useState<boolean>(false);
  const [lastEvent, setLastEvent] = useState<SSEEventData | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  const callbacksRef = useRef<UseSSECallbacks | undefined>(callbacks);
  const lastEventIdRef = useRef<number | null>(null);

  // Keep latest callbacks without re-triggering connection effect
  useEffect(() => {
    callbacksRef.current = callbacks;
  }, [callbacks]);

  useEffect(() => {
    if (!accessToken) {
      setIsConnected(false);
      return;
    }
    let reconnectTimer: any = null;
    let isMounted = true;
    let failures = 0;  // in a row; the wait before retrying grows with it (3 s, 6 s ... 60 s)
    const retryIn = () => Math.min(3000 * 2 ** Math.min(failures++, 5), 60000);

    const connect = async () => {
      try {
        if (!isMounted) return;

        // EventSource can't send headers, and a URL ends up in access logs, so the sign-in token never goes
        // in it: ask for a one-time ticket (sent with the normal Authorization header) and open the stream
        // with that. A new ticket is fetched for every (re)connect; each one works once, within a minute.
        const { ticket } = await api.getStreamTicket();
        // The effect may have been cleaned up while we waited (React StrictMode mounts twice in development).
        // Opening a stream now would leak it, and every leaked stream holds one of the browser's six
        // connections to this host until requests start hanging.
        if (!isMounted) return;
        // The ticket is the only credential in the URL: it works once, within a minute, and was issued to a
        // request that carried both the installation token and the sign-in token in headers (backend main.py).
        const queryParams = new URLSearchParams();
        queryParams.set('ticket', ticket);
        if (lastEventIdRef.current !== null) {
          queryParams.set('last_event_id', String(lastEventIdRef.current));
        }

        const queryString = queryParams.toString();
        const url = `${API_BASE}/events/stream${queryString ? `?${queryString}` : ''}`;

        eventSourceRef.current?.close();
        const es = new EventSource(url);
        eventSourceRef.current = es;

        es.onopen = () => {
          failures = 0;
          if (isMounted) setIsConnected(true);
        };

        es.onerror = () => {
          if (isMounted) {
            setIsConnected(false);
            es.close();
            reconnectTimer = setTimeout(connect, retryIn());
          }
        };

        const handleCustomEvent = (eventType: string) => (event: MessageEvent) => {
          try {
            const parsed = JSON.parse(event.data);
            
            // Extract event_id from SSE ID header or envelope
            if (event.lastEventId) {
              const numericId = parseInt(event.lastEventId, 10);
              if (!isNaN(numericId)) {
                lastEventIdRef.current = numericId;
              }
            } else if (parsed && parsed.event_id) {
              lastEventIdRef.current = parsed.event_id;
            }

            // Normalise payload: if wrapped in typed envelope, inner data is parsed.data
            const innerData = parsed && parsed.data !== undefined ? parsed.data : parsed;
            const projectId = parsed?.project_id;
            const eventId = parsed?.event_id;

            const eventPayload: SSEEventData = {
              type: eventType,
              data: innerData,
              event_id: eventId,
              project_id: projectId,
              timestamp: new Date()
            };

            setLastEvent(eventPayload);

            const cb = callbacksRef.current;
            if (cb?.onEvent) {
              cb.onEvent(eventPayload);
            }

            if (eventType === 'task_updated' && cb?.onTaskUpdated) {
              cb.onTaskUpdated(innerData);
            } else if (eventType === 'task_created' && cb?.onTaskCreated) {
              cb.onTaskCreated(innerData);
            } else if (eventType === 'task_deleted' && cb?.onTaskDeleted) {
              cb.onTaskDeleted(innerData);
            } else if (eventType === 'commit_processed' && cb?.onCommitProcessed) {
              cb.onCommitProcessed(innerData);
            } else if (eventType === 'reconciliation_created' && cb?.onReconciliation) {
              cb.onReconciliation(innerData);
            } else if (eventType === 'review_needed' && cb?.onReviewNeeded) {
              cb.onReviewNeeded(innerData);
            } else if (eventType === 'job_progress' && cb?.onJobProgress) {
              cb.onJobProgress(innerData);
            } else if (eventType === 'job_finished' && cb?.onJobFinished) {
              cb.onJobFinished(innerData);
            } else if (eventType === 'job_failed' && cb?.onJobFailed) {
              cb.onJobFailed(innerData);
            } else if (eventType === 'notification') {
              window.dispatchEvent(new CustomEvent('wipit:notification', { detail: innerData }));
            }
          } catch (e) {
            console.error(`Error parsing SSE event ${eventType}:`, e);
          }
        };

        // Complete set of WIPIT event types
        const eventTypes = [
          'task_updated',
          'task_created',
          'task_deleted',
          'commit_processed',
          'reconciliation_created',
          'review_needed',
          'review_rejected',
          'job_queued',
          'job_progress',
          'job_finished',
          'job_failed',
          'notification'
        ];

        eventTypes.forEach((type) => {
          es.addEventListener(type, handleCustomEvent(type));
        });
      } catch (err) {
        if (isMounted) {
          setIsConnected(false);
          // The session ended: the app is returning to sign-in, so don't keep asking for tickets.
          if (err instanceof ApiError && err.status === 401) return;
          reconnectTimer = setTimeout(connect, retryIn());
        }
      }
    };

    connect();

    return () => {
      isMounted = false;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
    };
  }, [accessToken]); // Reconnect when the session changes; callbacks are read via ref

  return { isConnected, connected: isConnected, lastEvent };
}
