from bots.youtube.studio_uploader import parse_uploader_args, run_youtube_batch


def run_bot(csv_path: str, dry_run: bool = False):
    return run_youtube_batch(
        csv_path=csv_path,
        video_filter="short",
        schedule_time="12:00",
        dry_run=dry_run,
    )


if __name__ == "__main__":
    args = parse_uploader_args("data/cronograma_21_posts.csv")
    run_bot(args.csv_path, dry_run=args.dry_run)
