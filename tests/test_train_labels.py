import unittest

from tools.dev import train_labels


class TrainLabelsTests(unittest.TestCase):
    def test_assign_artist_splits_groups_artist(self):
        tracks = {}
        artist_of = {}
        for index in range(18):
            artist = "artist_%02d" % (index // 2)
            for track_offset in range(2):
                track_id = "track_%02d_%d" % (index, track_offset)
                tracks[track_id] = {"mood/theme---happy", "mood/theme---calm"}
                artist_of[track_id] = artist
        split_of, report = train_labels.assign_artist_splits(
            tracks, artist_of, ["mood/theme---happy", "mood/theme---calm"], seed=7)
        self.assertTrue(all(track in tracks for track in tracks))
        self.assertEqual(set(split_of.values()), {"train", "val", "test"})
        self.assertEqual(report["tracks"]["train"] + report["tracks"]["val"]
                         + report["tracks"]["test"], len(tracks))
        self.assertEqual(report["missing_labels"]["train"], [])

    def test_train_softmax_separable(self):
        xs = [[1.0, 0.0], [0.0, 1.0], [1.0, 0.2], [0.2, 1.0]] * 4
        ys = [0, 1, 0, 1] * 4
        weights, bias, history = train_labels.train_softmax(
            xs, ys, 2, epochs=30, lr=0.05, batch_size=4, l2=0.0, seed=3,
            xs_val=xs, ys_val=ys)
        metrics = train_labels._evaluate_single(xs, ys, weights, bias, ["a", "b"])
        self.assertGreaterEqual(metrics["accuracy"], 0.99)
        self.assertTrue(history)

    def test_train_sigmoid_separable(self):
        xs = [[1.0, 0.0], [0.0, 1.0], [1.0, 0.2], [0.2, 1.0]] * 4
        ys = [[1, 0], [0, 1], [1, 0], [0, 1]] * 4
        weights, bias, history = train_labels.train_sigmoid(
            xs, ys, 2, epochs=30, lr=0.05, batch_size=4, l2=0.0, seed=3,
            xs_val=xs, ys_val=ys)
        probs = train_labels._multi_probs(xs, weights, bias, 2)
        thresholds = train_labels.calibrate_thresholds(probs, ys, 2)
        metrics = train_labels._evaluate_multi(
            xs, ys, weights, bias, ["a", "b"], thresholds)
        self.assertGreaterEqual(metrics["micro_f1"], 0.9)
        self.assertTrue(history)


if __name__ == "__main__":
    unittest.main()
