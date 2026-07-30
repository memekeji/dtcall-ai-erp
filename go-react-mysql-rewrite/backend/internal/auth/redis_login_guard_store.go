package auth

import (
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"
)

type RedisLoginGuardStore struct {
	client redis.UniversalClient
}

func NewRedisLoginGuardStore(client redis.UniversalClient) RedisLoginGuardStore {
	return RedisLoginGuardStore{client: client}
}

func (store RedisLoginGuardStore) Exists(ctx context.Context, key string) (bool, error) {
	count, err := store.client.Exists(ctx, key).Result()
	return count > 0, err
}

func (store RedisLoginGuardStore) Get(ctx context.Context, key string) ([]byte, error) {
	value, err := store.client.Get(ctx, key).Bytes()
	if errors.Is(err, redis.Nil) {
		return nil, nil
	}
	return value, err
}

func (store RedisLoginGuardStore) TTL(ctx context.Context, key string) (time.Duration, error) {
	return store.client.TTL(ctx, key).Result()
}

func (store RedisLoginGuardStore) Increment(ctx context.Context, key string) (int64, error) {
	for attempt := 0; attempt < 5; attempt++ {
		var result int64
		err := store.client.Watch(ctx, func(tx *redis.Tx) error {
			current, err := tx.Get(ctx, key).Bytes()
			if errors.Is(err, redis.Nil) {
				result = 1
			} else if err != nil {
				return err
			} else {
				value, err := parseDjangoRedisCacheInt(current)
				if err != nil {
					return err
				}
				result = value + 1
			}

			_, err = tx.TxPipelined(ctx, func(pipe redis.Pipeliner) error {
				pipe.Set(ctx, key, djangoRedisCacheInt(result), 0)
				return nil
			})
			return err
		}, key)
		if errors.Is(err, redis.TxFailedErr) {
			continue
		}
		if err != nil {
			return 0, err
		}
		return result, nil
	}
	return 0, errors.New("concurrent Redis login-attempt update did not stabilize")
}

func (store RedisLoginGuardStore) Expire(ctx context.Context, key string, ttl time.Duration) error {
	return store.client.Expire(ctx, key, ttl).Err()
}

func (store RedisLoginGuardStore) Set(ctx context.Context, key string, ttl time.Duration) error {
	return store.client.Set(ctx, key, djangoRedisCacheBool(true), ttl).Err()
}

func (store RedisLoginGuardStore) SetIfAbsent(ctx context.Context, key string, value []byte, ttl time.Duration) (bool, error) {
	return store.client.SetNX(ctx, key, value, ttl).Result()
}

func (store RedisLoginGuardStore) Delete(ctx context.Context, keys ...string) error {
	return store.client.Del(ctx, keys...).Err()
}

func djangoRedisCacheInt(value int64) []byte {
	if value >= 0 && value <= 0xff {
		return []byte{0x80, 0x04, 'K', byte(value), '.'}
	}
	if value >= 0 && value <= 0xffff {
		return []byte{0x80, 0x04, 'M', byte(value), byte(value >> 8), '.'}
	}
	return []byte(fmt.Sprintf("\\x80\\x04L%dL\\n.", value))
}

func djangoRedisCacheBool(value bool) []byte {
	if value {
		return []byte{0x80, 0x04, 0x88, '.'}
	}
	return []byte{0x80, 0x04, 0x89, '.'}
}

func parseDjangoRedisCacheInt(value []byte) (int64, error) {
	if len(value) < 4 || value[0] != 0x80 || (value[1] != 0x04 && value[1] != 0x05) {
		return 0, fmt.Errorf("unsupported Django Redis cache value")
	}
	offset := 2
	if value[offset] == 0x95 {
		if len(value) < offset+9 {
			return 0, fmt.Errorf("invalid Django Redis cache frame")
		}
		frameLength := binary.LittleEndian.Uint64(value[offset+1 : offset+9])
		if uint64(len(value)-(offset+9)) < frameLength {
			return 0, fmt.Errorf("truncated Django Redis cache frame")
		}
		offset += 9
	}
	if offset >= len(value) {
		return 0, fmt.Errorf("missing Django Redis cache value")
	}
	switch value[offset] {
	case 'K':
		if len(value) != offset+3 || value[offset+2] != '.' {
			return 0, fmt.Errorf("invalid Django Redis BININT1 value")
		}
		return int64(value[offset+1]), nil
	case 'M':
		if len(value) != offset+4 || value[offset+3] != '.' {
			return 0, fmt.Errorf("invalid Django Redis BININT2 value")
		}
		return int64(binary.LittleEndian.Uint16(value[offset+1 : offset+3])), nil
	default:
		return 0, fmt.Errorf("unsupported Django Redis integer opcode %q", value[offset])
	}
}
