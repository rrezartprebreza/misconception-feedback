package dev.rrezart.misconception.eval;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import dev.rrezart.misconception.model.Match;
import dev.rrezart.misconception.model.Submission;
import dev.rrezart.misconception.config.ModelLabel;
import dev.rrezart.misconception.language.LanguageContext;
import dev.rrezart.misconception.language.LanguageRegistry;
import dev.rrezart.misconception.model.ProgrammingLanguage;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.CommandLineRunner;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Pilot run: sends a gold-labelled set through the detector and prints agreement metrics.
 * Start with the "pilot" profile. By default it uses the synthetic set bundled in the jar; set
 * study.pilot.gold-file to a path to use an instructor-labelled file instead. Every run is also saved under
 * study.pilot.results-dir (study-data/results by default) with the model label in the file name.
 */
@Component
@Profile("pilot")
public class PilotRunner implements CommandLineRunner {

    private static final int ATTEMPTS = 4;

    private final LanguageContext context;
    private final ObjectMapper mapper;
    private final ProgrammingLanguage language;
    private final String goldFile;
    private final String modelLabel;
    private final String resultsDir;
    private final long pauseMillis;

    public PilotRunner(LanguageRegistry registry,
                       ObjectMapper mapper,
                       @Value("${study.pilot.gold-file:}") String goldFile,
                       ModelLabel modelLabel,
                       @Value("${study.pilot.results-dir:study-data/results}") String resultsDir,
                       @Value("${study.pilot.pause-ms:0}") long pauseMillis) {
        this.context = registry.defaultContext();
        this.mapper = mapper;
        this.language = context.language();
        this.goldFile = goldFile;
        this.modelLabel = modelLabel.value();
        this.resultsDir = resultsDir;
        this.pauseMillis = Math.max(0, pauseMillis);
    }

    @Override
    public void run(String... args) throws IOException {
        List<GoldItem> items = load();
        System.out.println("Running detector on " + items.size() + " items...");
        if (pauseMillis > 0) {
            System.out.printf("Pausing %d ms between answers to stay under the provider's rate limit (about %d min).%n",
                    pauseMillis, Math.max(1, items.size() * pauseMillis / 60_000));
        }
        int[] done = {0};
        int[] unparsed = {0};
        // Every answer is saved as soon as it is read, so a stopped run (daily rate limit, Ctrl+C) continues.
        String safeModel = modelLabel.replaceAll("[^A-Za-z0-9._-]", "_");
        Path progress = Path.of(resultsDir).resolve("partial-" + safeModel + ".jsonl");
        Files.createDirectories(progress.getParent());
        Map<String, Saved> earlier = readProgress(progress);
        System.out.println("Already answered in an earlier run: " + earlier.size());
        PilotEvaluator.Detailed detailed = PilotEvaluator.evaluateDetailed(items, submission -> {
            String id = items.get(done[0]).id();
            done[0]++;
            Saved answer = earlier.get(id);
            if (answer == null) {
                pause(pauseMillis);
                int before = unparsed[0];
                List<Match> matches = detectWithRetry(submission, unparsed);
                answer = new Saved(id, matches, unparsed[0] > before, Instant.now().toString());
                append(progress, answer);
                System.out.println("  answer " + done[0] + "/" + items.size());
            } else if (answer.unreadable()) {
                unparsed[0]++;
            }
            return answer.matches();
        }, context.catalogue());
        System.out.println(PilotEvaluator.formatDetailed(detailed));
        Path note = Path.of(resultsDir).resolve("unparsed-" + safeModel + ".txt");
        Files.writeString(note, String.valueOf(unparsed[0]));
        System.out.println("Answers with no readable reply after " + ATTEMPTS + " attempts: " + unparsed[0]);
        Path saved = ResultsWriter.write(mapper, Path.of(resultsDir), language.id(), modelLabel, Instant.now(), detailed);
        System.out.println("Saved " + saved + " (and a .txt summary next to it). Model label: " + modelLabel);
    }

    /**
     * A model sometimes returns cut-off or invalid JSON. Ask again; if every attempt is unreadable, count the
     * answer as "nothing detected" and count it, so the number can be reported. Other errors still stop the run.
     */
    private List<Match> detectWithRetry(Submission submission, int[] unparsed) {
        for (int attempt = 1; attempt <= ATTEMPTS; attempt++) {
            try {
                return context.feedback().detectOnly(submission);
            } catch (RuntimeException e) {
                if (!isUnreadableReply(e)) {
                    throw e;
                }
                System.out.println("  unreadable reply, attempt " + attempt + " of " + ATTEMPTS);
                pause(pauseMillis);
            }
        }
        unparsed[0]++;
        return List.of();
    }

    private static boolean isUnreadableReply(Throwable error) {
        for (Throwable t = error; t != null; t = t.getCause()) {
            if (t instanceof JsonProcessingException) {
                return true;
            }
        }
        return false;
    }

    public record Saved(String id, List<Match> matches, boolean unreadable, String at) {
    }

    private Map<String, Saved> readProgress(Path file) throws IOException {
        Map<String, Saved> saved = new HashMap<>();
        if (Files.exists(file)) {
            for (String line : Files.readAllLines(file)) {
                try {
                    Saved answer = mapper.readValue(line, Saved.class);
                    saved.put(answer.id(), answer);
                } catch (JsonProcessingException cutOff) {
                    System.out.println("  ignoring an incomplete saved line");
                }
            }
        }
        return saved;
    }

    private void append(Path file, Saved answer) {
        try {
            String line = mapper.writer().without(SerializationFeature.INDENT_OUTPUT).writeValueAsString(answer);
            Files.writeString(file, line + "\n", StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (IOException e) {
            throw new UncheckedIOException("Could not save progress to " + file, e);
        }
    }

    private static void pause(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Pilot interrupted", e);
        }
    }

    private List<GoldItem> load() throws IOException {
        TypeReference<List<GoldItem>> type = new TypeReference<>() {
        };
        if (goldFile != null && !goldFile.isBlank()) {
            return mapper.readValue(Files.readString(Path.of(goldFile)), type);
        }
        try (InputStream in = PilotRunner.class.getResourceAsStream(language.goldResource())) {
            if (in == null) {
                throw new IOException("Bundled synthetic gold set not found: " + language.goldResource());
            }
            return mapper.readValue(in, type);
        }
    }
}
