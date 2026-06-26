from matlab_agent.startup import launch
if __name__=='__main__':
    import sys
    if sys.argv[1:2]==['--gpu-release']:
        from matlab_agent.gpu_release import main
        main()
        raise SystemExit(0)
    if sys.argv[1:2]==['--live-snapshot']:
        from matlab_agent.live_capture import main
        raise SystemExit(main(sys.argv[2:]))
    if sys.argv[1:2]==['--solve-request']:
        from matlab_agent.request_worker import main
        raise SystemExit(main())
    raise SystemExit(launch())
