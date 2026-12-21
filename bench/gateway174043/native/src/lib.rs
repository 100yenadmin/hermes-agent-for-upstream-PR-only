//! Outbound-only transport experiment. One ephemeral loopback listener per
//! synthetic client. No gateway authentication, control plane or live traffic.
use futures_util::{SinkExt, StreamExt};
use pyo3::{exceptions::PyValueError, prelude::*};
use std::collections::VecDeque;
use std::sync::{Arc, Mutex, OnceLock};
use tokio::time::{sleep_until, Duration, Instant};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpListener,
    runtime::{Builder, Runtime},
    sync::Notify,
    task::JoinHandle,
};
use tokio_tungstenite::{accept_async, tungstenite::Message};

type Frame = (bool, Vec<u8>);
type Error = Box<dyn std::error::Error + Send + Sync>;
const MAX_BATCH: usize = 32;
const GET: &[u8] = b"GET /events HTTP/1.1\r\nHost: localhost\r\n\r\n";
const OK: &[u8] =
    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n";

#[derive(Default)]
struct Queue {
    frames: VecDeque<Frame>,
    bytes: usize,
    closed: bool,
    flushes: u64,
    sent: u64,
    early: usize,
    deadline: Option<Instant>,
    previous: Option<Instant>,
}

#[derive(Default)]
struct Mailbox {
    queue: Mutex<Queue>,
    wake: Notify,
}

impl Mailbox {
    fn close(&self) {
        let mut q = self.queue.lock().unwrap();
        q.closed = true;
        q.frames.clear();
        q.bytes = 0;
        self.wake.notify_one();
    }

    async fn batch(&self) -> Option<Vec<Frame>> {
        loop {
            let deadline = {
                let mut q = self.queue.lock().unwrap();
                if q.closed {
                    return None;
                }
                let n = q.frames.len().min(MAX_BATCH);
                let deadline = q.deadline.filter(|t| n < MAX_BATCH && *t > Instant::now());
                if n != 0 && deadline.is_none() {
                    q.deadline = None;
                    let batch: Vec<_> = q.frames.drain(..n).collect();
                    q.bytes -= batch.iter().map(|(_, data)| data.len()).sum::<usize>();
                    return Some(batch);
                }
                deadline
            };
            if let Some(at) = deadline {
                tokio::select! {
                    _ = sleep_until(at) => (),
                    _ = self.wake.notified() => (),
                }
                continue;
            }
            // One receiver. Notify retains a permit across the unlock/wait race.
            self.wake.notified().await;
        }
    }

    fn sent(&self, n: usize) {
        let mut q = self.queue.lock().unwrap();
        q.sent += n as u64;
        q.flushes += 1;
    }

    async fn run(&self, listener: TcpListener, mode: String) -> Result<(), Error> {
        let (mut stream, _) = listener.accept().await?;
        drop(listener);
        stream.set_nodelay(true)?;
        if mode == "sse" {
            // Fixed benchmark client only. The real HTTP server owns request setup.
            let mut request = [0; GET.len()];
            stream.read_exact(&mut request).await?;
            if request != GET {
                return Err("unexpected fixture request".into());
            }
            stream.write_all(OK).await?;
            let mut byte = [0u8];
            loop {
                tokio::select! {
                    _ = stream.read(&mut byte) => break,
                    batch = self.batch() => {
                        let Some(batch) = batch else { break };
                        let mut out = Vec::new();
                        for (_, data) in &batch { out.extend_from_slice(data); }
                        tokio::time::timeout(std::time::Duration::from_secs(30), stream.write_all(&out)).await??;
                        self.sent(batch.len());
                    }
                }
            }
        } else {
            let mut ws = accept_async(stream).await?;
            loop {
                tokio::select! {
                    incoming = ws.next() => match incoming {
                        Some(Ok(Message::Ping(_))) => ws.flush().await?,
                        Some(Ok(Message::Pong(_))) => (),
                        Some(Ok(Message::Close(_))) => { ws.flush().await?; break; }
                        _ => break,
                    },
                    batch = self.batch() => {
                        let Some(batch) = batch else { break };
                        let n = batch.len();
                        tokio::time::timeout(std::time::Duration::from_secs(30), async {
                        for (binary, data) in batch {
                            let frame = if binary {
                                Message::Binary(data.into())
                            } else {
                                Message::Text(String::from_utf8(data)?.into())
                            };
                            ws.feed(frame).await?;
                        }
                        ws.flush().await?;
                        Ok::<(), Error>(())
                        }).await??;
                        self.sent(n);
                    }
                }
            }
        }
        Ok(())
    }
}

#[pyclass]
struct Peer {
    inner: Arc<Mailbox>,
    task: JoinHandle<()>,
    #[pyo3(get)]
    port: u16,
    early: usize,
    frames: usize,
    bytes: usize,
}

#[pymethods]
impl Peer {
    #[new]
    fn new(mode: String, frames: usize, bytes: usize, coalesce: bool) -> PyResult<Self> {
        if !matches!(mode.as_str(), "text" | "pcm" | "sse") {
            return Err(PyValueError::new_err("unknown stream kind"));
        }
        static RT: OnceLock<Runtime> = OnceLock::new();
        let rt = RT.get_or_init(|| {
            Builder::new_multi_thread()
                .worker_threads(1)
                .enable_all()
                .build()
                .expect("transport runtime")
        });
        let listener = rt.block_on(TcpListener::bind(("127.0.0.1", 0)))?;
        let port = listener.local_addr()?.port();
        let inner = Arc::new(Mailbox::default());
        // Let role metadata and the first actual content through immediately.
        let early = if !coalesce {
            usize::MAX
        } else if mode == "text" {
            1
        } else {
            2
        };
        inner.queue.lock().unwrap().early = early;
        let writer = inner.clone();
        let task = rt.spawn(async move {
            // Every failure is terminal. Never resend partially written data.
            let _ = writer.run(listener, mode).await;
            writer.close();
        });
        Ok(Self {
            inner,
            task,
            port,
            early,
            frames,
            bytes,
        })
    }

    fn submit(&self, data: &[u8], binary: bool) -> bool {
        let mut q = self.inner.queue.lock().unwrap();
        if q.closed {
            return false;
        }
        if q.frames.len() >= self.frames || data.len() > self.bytes - q.bytes {
            q.closed = true;
            drop(q);
            self.close();
            return false;
        }
        let idle = q.frames.is_empty();
        let recent = self.early != usize::MAX
            && q.previous
                .replace(Instant::now())
                .is_some_and(|at| at.elapsed() < Duration::from_millis(1));
        if q.early > 0 {
            q.early -= 1;
        } else if idle && recent {
            // Fixed deadline from the first tail frame. Later arrivals cannot extend it.
            q.deadline = Some(Instant::now() + Duration::from_millis(1));
        }
        q.bytes += data.len();
        q.frames.push_back((binary, data.to_vec()));
        let full = q.frames.len() == MAX_BATCH;
        drop(q);
        if idle || full {
            self.inner.wake.notify_one();
        }
        true
    }

    // A logical end marker releases any pending tail without waiting for the timer.
    fn finish_batch(&self) {
        let mut q = self.inner.queue.lock().unwrap();
        q.early = self.early;
        q.deadline = None;
        self.inner.wake.notify_one();
    }

    fn stats(&self) -> (u64, u64, bool) {
        let q = self.inner.queue.lock().unwrap();
        (q.sent, q.flushes, q.closed)
    }

    fn close(&self) {
        self.inner.close();
        self.task.abort();
    }
}

impl Drop for Peer {
    fn drop(&mut self) {
        self.close();
    }
}

#[pymodule]
fn hermes_wire(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Peer>()
}
