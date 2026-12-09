package com.pht.snd;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

/**
 * 송신 대기 큐 (프로세스 내 메모리).
 * <p>
 * 정기 발행(신규 파싱 결과)과 재전송 요청이 같은 큐를 쓰며, 발행 스레드 1개가 순서대로 꺼내 RvPublisher 로 보낸다.
 * (subject 별 SEQ_NO 순서를 지키기 위해 발행은 단일 스레드)
 */
public class SendQueue {

    private static final Logger log = LoggerFactory.getLogger(SendQueue.class);

    private final BlockingQueue<SendRequest> queue = new LinkedBlockingQueue<>();
    private final RvPublisher publisher;
    private volatile boolean running = true;
    private Thread worker;

    public SendQueue(RvPublisher publisher) {
        this.publisher = publisher;
    }

    public void offer(SendRequest req) {
        queue.offer(req);
    }

    public int size() {
        return queue.size();
    }

    public void start() {
        worker = new Thread(this::loop, "snd-publish");
        worker.start();
    }

    public void stop() {
        running = false;
        if (worker != null) {
            worker.interrupt();
        }
    }

    private void loop() {
        while (running) {
            try {
                SendRequest req = queue.poll(1, TimeUnit.SECONDS);
                if (req == null) {
                    continue;
                }
                long queued = System.currentTimeMillis() - req.getCreatedAt();
                log.debug("Dequeued: {}, queued={}ms, remain={}", req, queued, queue.size());
                publisher.publish(req);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            } catch (RuntimeException e) {
                log.error("Publish loop error: {}", e.getMessage(), e);
            }
        }
        log.info("Publish loop stopped: remain={}", queue.size());
    }
}
