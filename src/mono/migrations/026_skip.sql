-- Categories of saving that aren't meant for retirement, separated by '|', such as shares bought for something else. The page's average leaves them out.
ALTER TABLE retirement ADD COLUMN skip TEXT NOT NULL DEFAULT '';
