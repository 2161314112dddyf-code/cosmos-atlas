package cosmos;

import org.apache.spark.scheduler.*;
import org.apache.spark.executor.TaskMetrics;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.io.IOException;

/** Native Spark listener; Java NIO JSONL evidence on Windows without Hadoop chmod. */
public final class LocalEventListener extends SparkListener {
    private final Path output;
    public LocalEventListener() {
        output = Paths.get(System.getenv("COSMOS_SPARK_EVENTS"));
    }
    private synchronized void append(String json) {
        try {
            Files.createDirectories(output.getParent());
            Files.writeString(output, json + "\n", StandardCharsets.UTF_8,
                StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (IOException ex) { throw new RuntimeException("Cannot retain Spark evidence", ex); }
    }
    @Override public void onJobStart(SparkListenerJobStart e) {
        append("{\"event\":\"JobStart\",\"job_id\":"+e.jobId()+",\"time_ms\":"+e.time()+"}");
    }
    @Override public void onJobEnd(SparkListenerJobEnd e) {
        append("{\"event\":\"JobEnd\",\"job_id\":"+e.jobId()+",\"time_ms\":"+e.time()+",\"result\":\""+e.jobResult().getClass().getSimpleName()+"\"}");
    }
    @Override public void onStageCompleted(SparkListenerStageCompleted e) {
        TaskMetrics m = e.stageInfo().taskMetrics();
        append("{\"event\":\"StageCompleted\",\"stage_id\":"+e.stageInfo().stageId()+
            ",\"tasks\":"+e.stageInfo().numTasks()+",\"executor_run_time_ms\":"+m.executorRunTime()+
            ",\"input_records\":"+m.inputMetrics().recordsRead()+",\"input_bytes\":"+m.inputMetrics().bytesRead()+
            ",\"memory_bytes_spilled\":"+m.memoryBytesSpilled()+",\"disk_bytes_spilled\":"+m.diskBytesSpilled()+"}");
    }
    @Override public void onApplicationEnd(SparkListenerApplicationEnd e) {
        append("{\"event\":\"ApplicationEnd\",\"time_ms\":"+e.time()+"}");
    }
}
